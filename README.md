# dxfdiff

Diff tool for `.dxf` (and `.dwg`) drawings. Compares two files and
highlights what changed, the same way a text diff highlights changed
lines - except here the "lines" are geometric entities (lines, circles,
arcs, polylines, text, block references, ...). Every entity is
classified as **unchanged**, **removed** or **added**; the result is
written out as a color-coded DXF file and/or a JSON report.

This is a lean fork of [NCD-CPD/Dxf_Diff](https://github.com/NCD-CPD/Dxf_Diff),
trimmed for scripted/library use: the Tk GUI, image rendering
(matplotlib) and "modified"-entity pairing (Hungarian matching via
scipy) are removed. A moved or re-texted entity therefore reports as a
separate **removed + added** pair, never as a single "modified" entity.
The only runtime dependency is [ezdxf](https://ezdxf.readthedocs.io/).

## How it works

1. Every entity in both drawings is reduced to a rounded, hashable
   signature (type, layer, geometry, text content) that ignores
   volatile bookkeeping fields like DXF handles.
2. Entities with a matching signature in both files are **unchanged**.
3. Anything left without a signature match on the other side is
   **removed** (old file only) or **added** (new file only). No
   move/edition pairing is attempted.

The result is written out as:

- A new **DXF file** where every entity is recolored and moved onto a
  `DIFF_*` layer according to its status, so you can open it in any
  CAD viewer (AutoCAD, LibreCAD, QCAD, ...) and toggle layers on/off.
- Optionally a **machine-readable JSON report** (summary counts +
  per-entity descriptions).

Color legend:

| Status            | Color | Layer           |
|-------------------|-------|-----------------|
| Unchanged         | gray  | `DIFF_UNCHANGED`|
| Removed (old only)| red, dashed | `DIFF_REMOVED` |
| Added (new only)  | green | `DIFF_ADDED`    |

Only the layers a given comparison actually needs are created - e.g. if
nothing was removed, `DIFF_REMOVED` simply doesn't exist in the output,
rather than every export always carrying every layer regardless of
whether anything uses it.

Unchanged geometry is copied from the **new** file (both copies are
geometrically identical by definition, but this keeps the diff DXF
consistent with the new drawing's current state/resources). Everything
that differs is copied from whichever file it actually came from -
`DIFF_REMOVED` from the old file, `DIFF_ADDED` from the new file.

### Export modes

There are two ways to write the diff result out as a DXF/DWG file:

- **Default (minimal):** a fresh, mostly-empty document containing only
  the classified entities on their `DIFF_*` layers. Resources an
  included entity actually needs - its text style (font, width,
  oblique, ...), block definition, linetype, dimension style - are
  still pulled in so it renders correctly; anything else from either
  file (other layers, unused blocks/styles, ...) is left out. Small and
  simple, good for a quick "what changed" file.
- **`--overlay`:** the output *is* the new file - every layer, block,
  style and entity it has is preserved exactly as-is - with the diff
  overlaid on top as extra `DIFF_*` layers. Unchanged entities need no
  extra copy (they're already there); added entities get an additional
  highlighted duplicate on their `DIFF_ADDED` layer right next to their
  normal, unhighlighted original; removed entities (which don't exist
  in the new file) are added from the old file. **Turn the `DIFF_*`
  layers off in your CAD viewer and you're looking at exactly the
  unmodified new file** - turn them on to see the diff overlaid on it.
  This is the more useful export for actually continuing to work in the
  new drawing while keeping the diff as a reference overlay.
  `--no-unchanged` has no effect in this mode (there's nothing to omit
  - unchanged entities are already native, not a separate copy).

Every exported DXF/DWG also gets its saved view fitted to the actual
content: header extents (`$EXTMIN`/`$EXTMAX`) are set from the real
geometry instead of ezdxf's empty-drawing placeholder, modelspace is
forced active (`$TILEMODE`), and the `*Active` viewport is centered on
everything. Without this, opening the file could show an empty area or
a leftover paperspace layout tab - most noticeable in `--overlay` mode,
since it inherits whatever view/active-tab the new file was last saved
with. In `--overlay` mode, added entities that are block references
(`INSERT`) reuse the new file's own block definition instead of
re-importing it as a spurious duplicate (e.g. `CHAIR` becoming
`CHAIR`+`CHAIR0`), and entities like `DIMENSION` that need extra
document-binding steps (e.g. regenerating their rendered geometry
block) get them correctly instead of coming out with missing/invalid
geometry - both are the kind of structural problem that makes a strict
viewer flag the file for an automatic repair pass on open. As a last
line of defense, every export also runs ezdxf's own structural audit,
fixing anything it can fix automatically; if something remains that it
can't fix, dxfdiff prints a warning naming it rather than silently
shipping a file a stricter CAD application would need to repair itself.

### File version

Pick the DXF/DWG format version to save `-o/--output` as with
`--dxf-version`. This matters because CAD applications can only open
files up to their own format generation - e.g. AutoCAD 2013 through
2017 all use the "R2013" format and cannot open a file saved in a newer
one at all. If you don't pick one, a `.dxf` keeps whichever version it
already has (usually inherited from the new file) and a `.dwg` defaults
to R2018 - explicitly choosing a version matching your actual CAD
software avoids that mismatch.

## Install

```bash
pip install -e .
```

Requires Python 3.9+; runtime dependency: `ezdxf` only.

### DWG support (optional)

`.dwg` files are supported transparently, both as input and as
`-o/--output`, by shelling out to the free **ODA File Converter** (via
`ezdxf`'s `odafc` addon) to convert to/from DXF on the fly. `.dxf`
files work out of the box with no extra install; `.dwg` files require:

1. Installing the ODA File Converter from the Open Design Alliance:
   https://www.opendesign.com/guestfiles/oda_file_converter
   (see also the [ezdxf odafc docs](https://ezdxf.readthedocs.io/en/stable/addons/odafc.html))
2. Making sure it's on your `PATH`, or installed in its default location
   (dxfdiff/ezdxf auto-detects common install paths on Windows/Linux/macOS).

If it's missing, dxfdiff reports a clear error with the download link
instead of crashing - everything else works fine with `.dxf`-only inputs.

Both files in a comparison are converted to the **same** explicit DXF
version (`R2018` by default) with the converter's structural repair pass
(`audit`) enabled, rather than each file auto-detecting its own native
DWG version - two independently-detected versions can otherwise produce
subtly different DXF representations that look like a massive diff even
when the drawings barely changed.

If a comparison still comes back wildly lopsided (e.g. almost everything
shows as removed and almost nothing as added/unchanged), dxfdiff prints
a warning (and includes it in the JSON report) rather than presenting it
as a real large-scale change - see "Troubleshooting a lopsided diff"
below.

Known upstream quirk: on Windows, converting `.dwg` (via the ODA File
Converter subprocess) can briefly flash a console/GUI window even
though ezdxf already asks Windows to keep it hidden - the converter is
fundamentally a GUI app being driven headlessly, and not every version
honors that request. This is cosmetic and doesn't affect the
conversion result; there's no dxfdiff-side fix for it.

## Command line usage

```bash
# shorthand (implies "compare")
dxfdiff old.dxf new.dxf

# full form with outputs
dxfdiff compare old.dxf new.dxf -o diff.dxf --json report.json

# .dwg works too (requires the ODA File Converter, see above), and can be mixed with .dxf
dxfdiff compare old.dwg new.dwg -o diff.dwg

# only compare specific layers, coarser tolerance, fail CI on any diff
dxfdiff compare old.dxf new.dxf --layers WALLS,DOORS --precision 2 --fail-on-diff -q

# export the new file with the diff on hidden DIFF_* layers
dxfdiff compare old.dxf new.dxf -o diff.dxf --overlay --hide-layers removed,added
```

Key options (`dxfdiff compare -h` for the full list):

- `-o/--output FILE.dxf|FILE.dwg` - write the color-coded diff as DXF or DWG
- `--overlay` - write the full new file with the diff overlaid as extra layers, instead
  of a minimal diff-only document - see "Export modes" above
- `--dxf-version {R2000,R2004,R2007,R2010,R2013,R2018}` - format version for `-o/--output`
  (default: the new file's own version, or R2018 for a fresh `.dwg`) - see "File version" above
- `--precision N` - decimal places used to compare coordinates (default 4)
- `--layers L1,L2` / `--ignore-layers L1,L2` - restrict the comparison to specific layers
- `--types T1,T2` / `--ignore-types T1,T2` - restrict the comparison to (or exclude) specific
  DXF entity types (e.g. `--ignore-types HATCH,DIMENSION` to skip entity types you don't need diffed at all)
- `--include-paperspace` - also diff paperspace layouts (modelspace only by default)
- `--explode-blocks` - compare each block reference's (`INSERT`) actual geometry instead
  of treating it as one atomic entity - see "Block references" below
- `--no-unchanged` - leave unchanged geometry out of the DXF output
- `--hide-layers LIST` - turn off (not omit) the matching `DIFF_*` layer(s) by default in the
  exported `-o/--output` DXF/DWG file - entities stay in the file, a CAD viewer can toggle the
  layer back on
- `--json FILE.json` - machine-readable report (summary counts + per-entity descriptions)
- `--fail-on-diff` - exit code 1 if the drawings differ (handy in CI)

Running `dxfdiff` with no arguments prints help.

### Block references

By default, a block reference (`INSERT` - furniture, fixtures, room
labels, etc. inserted as a block) is compared as one atomic entity: it
only shows as unchanged if the referenced block name, insertion point,
rotation and scale all match. A change made *inside* the block's
definition (e.g. a fixture within a "room" block was resized) is
invisible to the diff by default - the `INSERT` itself still looks
identical.

Enable `--explode-blocks` to compare each block reference's actual
transformed geometry instead. This is non-destructive (uses ezdxf's
`virtual_entities()`, your files are never modified) and correctly
handles nested blocks and the "layer 0 floats to the container's layer"
convention. It's off by default because it increases entity counts
(and therefore comparison time) on drawings that make heavy use of
blocks, and because block references are frequently intentionally
atomic (e.g. furniture placed as blocks that shouldn't be diffed
vertex-by-vertex) - turn it on when you specifically need to see inside
block definitions.

## Library usage

```python
from dxfdiff.core import diff_documents
from dxfdiff.io_utils import load_document, save_document
from dxfdiff.render import build_diff_document, with_hidden_layers

old_doc = load_document("old.dxf")  # also accepts .dwg
new_doc = load_document("new.dwg")

result = diff_documents(old_doc, new_doc, precision=4)
print(result.counts())  # {'unchanged': ..., 'removed': ..., 'added': ...}

diff_doc = build_diff_document(result, old_doc, new_doc)
save_document(diff_doc, "diff.dxf")  # or "diff.dwg"

# or: the full new drawing with the diff on hidden layers (task-publishing flow)
diff_doc = build_diff_document(result, old_doc, new_doc, overlay=True)
export_doc = with_hidden_layers(diff_doc, ["unchanged", "removed", "added"])
save_document(export_doc, "published.dwg", version="R2010")
```

`diff_documents` also accepts `layers`/`ignore_layers`,
`entity_types`/`ignore_entity_types`, `include_paperspace` and
`explode_blocks` (same meanings as the CLI flags above), plus an optional
`layer_map` — a `Callable[[str], str]` applied to the layer inside the
comparison signature. Documents are not modified; renamed layers compare as
unchanged instead of removed+added pairs, which is how consumers bridge
vocabulary drift between two drawings:

```python
rename = {"КР": "0", "ВК": "Сантех_оборудование"}
result = diff_documents(old_doc, new_doc, layer_map=rename.get)
```

## Troubleshooting a lopsided diff

If a comparison reports something like "3700 removed, 3 added, 0
unchanged" for two drawings that should be nearly identical, that's a
**loading** problem, not a real diff - dxfdiff will print a warning
(console/JSON `warning` field) whenever one side has drastically fewer
comparable entities than the other. `result.totals()` /
`report["totals"]` show the raw old/new entity counts so you can confirm
this at a glance. Common causes, roughly in order of likelihood:

- **External references (xrefs).** If a file's geometry lives in an
  xref rather than directly in the drawing, and the xref target isn't
  resolvable during conversion/loading (e.g. the referenced file isn't
  next to the .dwg), that geometry won't show up at all. Bind/insert
  the xrefs, or point dxfdiff at the resolved/exported version of the
  file.
- **Content on a different layout.** dxfdiff only reads modelspace by
  default; enable `--include-paperspace` if the drawing keeps geometry
  on a paperspace layout.
- **A partial/failed DWG conversion.** Open the file directly in a CAD
  viewer to confirm it actually contains the expected geometry before
  assuming dxfdiff is at fault.

This is different from a change that's hidden *inside* a block
definition (see "Block references" above) - that shows up as a
plausible, balanced diff count, just missing the specific change; a
lopsided diff means large chunks of a file didn't load at all.

## Limitations

- Comparison operates on modelspace by default (`--include-paperspace`
  to also diff paperspace layouts).
- Block references (`INSERT`) are compared as atomic entities (name,
  position, rotation, scale) by default - their internal block
  definitions are not diffed separately unless `--explode-blocks` is
  enabled (see "Block references" above).
- Complex entities without a dedicated geometric extractor (e.g.
  `HATCH`, `DIMENSION`) fall back to a bounding-box signature, which is
  coarser than a full geometric comparison. Use `--ignore-types
  HATCH,DIMENSION` to skip these entirely if you don't need them
  diffed at all.
- There is no "modified" status: an entity that moved or was re-texted
  appears as a removed + added pair (this fork dropped the
  move/edition pairing machinery on purpose).
- `.dwg` files are converted to/from DXF via the external ODA File
  Converter process, which adds a small delay per file and must be
  installed separately (see "DWG support" above).

## Tests

```bash
pip install -e ".[dev]"
pytest
```

## License

MIT - see [LICENSE](LICENSE).
