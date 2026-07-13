# dxfdiff

Graphical diff tool for `.dxf` drawings. Compares two DXF files and
highlights what changed, the same way a text/word diff highlights
changed lines — except here the "lines" are geometric entities (lines,
circles, arcs, polylines, text, block references, ...).

Built on [ezdxf](https://ezdxf.readthedocs.io/) for reading/writing DXF
and matplotlib for rendering.

## How it works

1. Every entity in both drawings is reduced to a rounded, hashable
   signature (type, layer, geometry, text content) that ignores
   volatile bookkeeping fields like DXF handles.
2. Entities with a matching signature in both files are **unchanged**.
3. Leftover entities are grouped by type+layer and greedily paired by
   nearest centroid distance to detect **modified** entities (moved,
   resized, retexted, etc).
4. Anything still unpaired is **removed** (old file only) or **added**
   (new file only).

The result is written out as:

- A new **DXF file** where every entity is recolored and moved onto a
  `DIFF_*` layer according to its status, so you can open it in any
  CAD viewer (AutoCAD, LibreCAD, QCAD, ...) and toggle layers on/off.
- Optionally a **PNG/SVG image** for a quick look without a CAD app.

Color legend:

| Status              | Color         | Layer                |
|----------------------|--------------|-----------------------|
| Unchanged            | gray          | `DIFF_UNCHANGED`      |
| Removed (old only)   | red, dashed   | `DIFF_REMOVED`        |
| Added (new only)     | green         | `DIFF_ADDED`          |
| Modified - old value | orange, dashed| `DIFF_MODIFIED_OLD`   |
| Modified - new value | cyan          | `DIFF_MODIFIED_NEW`   |

Note: when a modified entity sits at exactly the same location in both
files (e.g. edited text at the same insertion point), the new (cyan)
version will visually cover the old (orange) one. Toggle the
`DIFF_MODIFIED_OLD` layer off in your CAD viewer, or use the GUI's
visibility checkboxes / the `--hide` CLI flag, to see the old value.

## Install

```bash
pip install -e .
```

Requires Python 3.9+. The GUI needs Tk bindings for your Python
(`python3-tk` on Debian/Ubuntu, `python3-tkinter` on Fedora, bundled by
default on Windows/macOS python.org installers). The CLI works without
Tk.

## Command line usage

```bash
# shorthand (implies "compare")
dxfdiff old.dxf new.dxf

# full form with outputs
dxfdiff compare old.dxf new.dxf -o diff.dxf --png diff.png --json report.json

# only compare specific layers, coarser tolerance, fail CI on any diff
dxfdiff compare old.dxf new.dxf --layers WALLS,DOORS --precision 2 --fail-on-diff -q

# render an image with the unchanged geometry and old-modified ghosts hidden
dxfdiff compare old.dxf new.dxf --png diff.png --hide unchanged,modified_old
```

Key options (`dxfdiff compare -h` for the full list):

- `-o/--output FILE.dxf` - write the color-coded diff as DXF
- `--png FILE.png` / `--svg FILE.svg` - render an image
- `--precision N` - decimal places used to compare coordinates (default 4)
- `--max-move-distance D` - cap how far an entity can move and still count as "modified" instead of separate removed+added (default: auto, 10% of the drawing's bounding-box diagonal)
- `--layers L1,L2` / `--ignore-layers L1,L2` - restrict the comparison to specific layers
- `--no-unchanged` - leave unchanged geometry out of the DXF/image output
- `--hide LIST` - hide diff categories in the rendered image only (`unchanged,removed,added,modified_old,modified_new`)
- `--json FILE.json` - machine-readable report (summary counts + per-entity descriptions)
- `--fail-on-diff` - exit code 1 if the drawings differ (handy in CI)

## GUI

```bash
dxfdiff gui
# or preload files:
dxfdiff gui old.dxf new.dxf
# running with no arguments at all also opens the GUI:
dxfdiff
```

The GUI lets you browse for the two files, adjust precision, run the
comparison on a background thread, pan/zoom the rendered diff, toggle
visibility per diff category, browse the list of individual changes,
and export the result as DXF or an image.

## Library usage

```python
import ezdxf
from dxfdiff.core import diff_documents
from dxfdiff.render import build_diff_document, render_to_file

old_doc = ezdxf.readfile("old.dxf")
new_doc = ezdxf.readfile("new.dxf")

result = diff_documents(old_doc, new_doc, precision=4)
print(result.counts())  # {'unchanged': ..., 'removed': ..., 'added': ..., 'modified': ...}

diff_doc = build_diff_document(result, old_doc, new_doc)
diff_doc.saveas("diff.dxf")
render_to_file(diff_doc, "diff.png")
```

## Limitations

- Comparison operates on modelspace by default (`--include-paperspace`
  to also diff paperspace layouts).
- Block references (`INSERT`) are compared as atomic entities (name,
  position, rotation, scale) - their internal block definitions are
  not diffed separately.
- Complex entities without a dedicated geometric extractor (e.g.
  `HATCH`, `DIMENSION`) fall back to a bounding-box signature, which is
  coarser than a full geometric comparison.

## Tests

```bash
pip install -e ".[dev]"
pytest
```
