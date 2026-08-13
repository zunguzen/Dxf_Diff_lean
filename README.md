# dxfdiff

[![CI](https://github.com/NCD-CPD/Dxf_Diff/actions/workflows/ci.yml/badge.svg)](https://github.com/NCD-CPD/Dxf_Diff/actions/workflows/ci.yml)

Graphical diff tool for `.dxf` (and `.dwg`) drawings. Compares two files
and highlights what changed, the same way a text/word diff highlights
changed lines — except here the "lines" are geometric entities (lines,
circles, arcs, polylines, text, block references, ...).

Built on [ezdxf](https://ezdxf.readthedocs.io/) for reading/writing DXF
and matplotlib for rendering.

## How it works

1. Every entity in both drawings is reduced to a rounded, hashable
   signature (type, layer, geometry, text content) that ignores
   volatile bookkeeping fields like DXF handles.
2. Entities with a matching signature in both files are **unchanged**.
3. Leftover entities are grouped by type+layer and paired by centroid
   distance to detect **modified** entities (moved, resized, retexted,
   etc) - see "Matching mode" below for how pairs are chosen.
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

Only the layers a given comparison actually needs are created - e.g. if
nothing was removed, `DIFF_REMOVED` simply doesn't exist in the output,
rather than every export always carrying all 5 layers regardless of
whether anything uses them.

Unchanged geometry is copied from the **new** file (both copies are
geometrically identical by definition, but this keeps the diff DXF
consistent with the new drawing's current state/resources). Everything
that differs is copied from whichever file it actually came from -
`DIFF_REMOVED` from the old file, `DIFF_ADDED`/`DIFF_MODIFIED_NEW` from
the new file, `DIFF_MODIFIED_OLD` from the old file.

Note: when a modified entity sits at exactly the same location in both
files (e.g. edited text at the same insertion point), the new (cyan)
version will visually cover the old (orange) one. Toggle the
`DIFF_MODIFIED_OLD` layer off in your CAD viewer, or use the GUI's
visibility checkboxes / the `--hide` CLI flag, to see the old value.

### Export modes

There are two ways to write the diff result out as a DXF/DWG file:

- **Default (minimal):** a fresh, mostly-empty document containing only
  the classified entities on their `DIFF_*` layers. Resources an
  included entity actually needs - its text style (font, width,
  oblique, ...), block definition, linetype, dimension style - are
  still pulled in so it renders correctly; anything else from either
  file (other layers, unused blocks/styles, ...) is left out. Small and
  simple, good for a quick "what changed" file.
- **`--overlay` (CLI) / "Preserve new file structure (overlay diff)"
  (GUI):** the output *is* the new file - every layer, block, style and
  entity it has is preserved exactly as-is - with the diff overlaid on
  top as extra `DIFF_*` layers. Unchanged entities need no extra copy
  (they're already there); added/modified-new entities get an
  additional highlighted duplicate on their `DIFF_*` layer right next
  to their normal, unhighlighted original; removed/modified-old
  entities (which don't exist in the new file) are added from the old
  file. **Turn the `DIFF_*` layers off in your CAD viewer and you're
  looking at exactly the unmodified new file** - turn them on to see
  the diff overlaid on it. This is the more useful export for actually
  continuing to work in the new drawing while keeping the diff as a
  reference overlay, at the cost of some duplicated geometry on the
  changed layers. `--no-unchanged`/`include_unchanged` has no effect in
  this mode (there's nothing to omit - unchanged entities are already
  native, not a separate copy).

Every exported DXF/DWG also gets its saved view fitted to the actual
content: header extents (`$EXTMIN`/`$EXTMAX`) are set from the real
geometry instead of ezdxf's empty-drawing placeholder, modelspace is
forced active (`$TILEMODE`), and the `*Active` viewport is centered on
everything. Without this, opening the file could show an empty area or
a leftover paperspace layout tab - most noticeable in `--overlay` mode,
since it inherits whatever view/active-tab the new file was last saved
with. In `--overlay` mode, added/modified-new entities that are block
references (`INSERT`) reuse the new file's own block definition instead
of re-importing it as a spurious duplicate (e.g. `CHAIR` becoming
`CHAIR`+`CHAIR0`), and entities like `DIMENSION` that need extra
document-binding steps (e.g. regenerating their rendered geometry
block) get them correctly instead of coming out with missing/invalid
geometry - both are the kind of structural problem that makes a strict
viewer flag the file for an automatic repair pass on open. As a last
line of defense, every export also runs ezdxf's own structural audit,
fixing anything it can fix automatically; if something remains that it
can't fix, dxfdiff prints a warning (or shows a GUI popup) naming it
rather than silently shipping a file a stricter CAD application would
need to repair itself.

### File version

Pick the DXF/DWG format version to save `-o/--output` as with
`--dxf-version` (CLI) or, in the GUI, from the "Export Diff File..."
dialog itself - it combines the file path (with a Browse... button for
the native Save As dialog) and the format version dropdown in one
window, defaulting to a suggested filename and the diff document's own
version. This matters because CAD
applications can only open files up to their own format generation -
e.g. AutoCAD 2013 through 2017 all use the "R2013" format and cannot
open a file saved in a newer one at all. If you don't pick one, a
`.dxf` keeps whichever version it already has (usually inherited from
the new file) and a `.dwg` defaults to R2018 - explicitly choosing a
version matching your actual CAD software avoids that mismatch.

## Install

```bash
pip install -e .
```

Requires Python 3.9+. The GUI needs Tk bindings for your Python
(`python3-tk` on Debian/Ubuntu, `python3-tkinter` on Fedora, bundled by
default on Windows/macOS python.org installers). The CLI works without
Tk.

### DWG support (optional)

`.dwg` files are supported transparently, both as input and as `-o/--output`,
by shelling out to the free **ODA File Converter** (via `ezdxf`'s `odafc`
addon) to convert to/from DXF on the fly. `.dxf` files work out of the box
with no extra install; `.dwg` files require:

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
a warning (and includes it in the JSON report / shows it as a GUI popup)
rather than presenting it as a real large-scale change - see
"Troubleshooting a lopsided diff" below.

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
dxfdiff compare old.dxf new.dxf -o diff.dxf --png diff.png --json report.json

# .dwg works too (requires the ODA File Converter, see above), and can be mixed with .dxf
dxfdiff compare old.dwg new.dwg -o diff.dwg

# only compare specific layers, coarser tolerance, fail CI on any diff
dxfdiff compare old.dxf new.dxf --layers WALLS,DOORS --precision 2 --fail-on-diff -q

# render an image with the unchanged geometry and old-modified ghosts hidden
dxfdiff compare old.dxf new.dxf --png diff.png --hide unchanged,modified_old
```

Key options (`dxfdiff compare -h` for the full list):

- `-o/--output FILE.dxf|FILE.dwg` - write the color-coded diff as DXF or DWG
- `--overlay` - write the full new file with the diff overlaid as extra layers, instead
  of a minimal diff-only document - see "Export modes" above
- `--dxf-version {R2000,R2004,R2007,R2010,R2013,R2018}` - format version for `-o/--output`
  (default: the new file's own version, or R2018 for a fresh `.dwg`) - see "File version" above
- `--png FILE.png` / `--svg FILE.svg` - render an image
- `--precision N` - decimal places used to compare coordinates (default 4)
- `--max-move-distance D` - cap how far an entity can move and still count as "modified" instead of separate removed+added (default: auto, 10% of the drawing's bounding-box diagonal)
- `--matching {optimal,greedy,none}` - how leftover entities are paired as "modified" (default `optimal`; `none` skips pairing entirely and is much cheaper if you only need removed/added) - see "Matching mode" below
- `--optimal-match-limit N` - per-component entity count above which `--matching optimal` falls back to greedy for just that component (default 500) - see "Matching mode" below
- `--layers L1,L2` / `--ignore-layers L1,L2` - restrict the comparison to specific layers
- `--types T1,T2` / `--ignore-types T1,T2` - restrict the comparison to (or exclude) specific
  DXF entity types (e.g. `--ignore-types HATCH,DIMENSION` to skip entity types you don't need diffed at all)
- `--include-paperspace` - also diff paperspace layouts (modelspace only by default)
- `--explode-blocks` - compare each block reference's (`INSERT`) actual geometry instead
  of treating it as one atomic entity - see "Block references" below
- `--no-unchanged` - leave unchanged geometry out of the DXF/image output
- `--hide LIST` - hide diff categories in the rendered image only (`unchanged,removed,added,modified_old,modified_new`)
- `--hide-layers LIST` - turn off (not omit) the matching `DIFF_*` layer(s) by default in the
  exported `-o`/`--output` DXF/DWG file - entities stay in the file, a CAD viewer can toggle the
  layer back on; independent of `--hide`, which only affects the rendered image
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

The GUI lets you browse for the two files (`.dxf` or `.dwg`), adjust
precision, optionally include paperspace layouts / explode blocks /
preserve the new file's full structure (overlay mode - see "Export
modes" above; also applies to the live preview, not just export),
pick a matching mode (optimal/greedy/none - see "Matching mode" below),
run the comparison on a background thread with a progress bar and
staged status text (reading files, converting DWG, comparing,
rendering), pan/zoom the rendered diff, toggle visibility per diff
category, browse the list of individual changes, and export the result
as DXF, DWG or an image. Exporting as DXF/DWG opens a single dialog
combining the file path and format version (see "File version" above)
so you can match your CAD application's format generation. Whatever
categories are unchecked in the legend at export time are turned off
(not omitted - still toggleable back on in a CAD viewer) on their
`DIFF_*` layer in the exported DXF/DWG file too, same as they already
are in the live preview and rendered image. Panning a complex diff
(zoom-to-rectangle already only redraws once, when you release the
mouse) shifts the already-rendered image directly rather than
re-rendering the drawing on every pixel of mouse movement, which would
otherwise make the UI feel like it's freezing while dragging on a
large/complex drawing - the real, precise redraw still happens once
when you release. The UI stays responsive throughout
since the file loading/conversion, diffing and DXF rendering all
happen off the main thread. Starting a new comparison always clears
the previous drawing/results first, so nothing from an earlier run
lingers on screen or in the pan/zoom history.

### Block references

By default, a block reference (`INSERT` - furniture, fixtures, room
labels, etc. inserted as a block) is compared as one atomic entity: it
only shows as "modified" if the referenced block name, insertion
point, rotation or scale changes. A change made *inside* the block's
definition (e.g. a fixture within a "room" block was resized) is
invisible to the diff by default - the `INSERT` itself still looks
identical.

Enable `--explode-blocks` (CLI) or "Explode blocks" (GUI) to compare
each block reference's actual transformed geometry instead. This is
non-destructive (uses ezdxf's `virtual_entities()`, your files are
never modified) and correctly handles nested blocks and the "layer 0
floats to the container's layer" convention. It's off by default
because it increases entity counts (and therefore comparison time) on
drawings that make heavy use of blocks, and because block references
are frequently intentionally atomic (e.g. furniture placed as blocks
that shouldn't be diffed vertex-by-vertex) - turn it on when you
specifically need to see inside block definitions.

### Matching mode

Once exact-signature matching removes everything unchanged, each
(type, layer) group of leftover entities still needs its old entries
paired up with its new entries to detect "modified" (as opposed to a
separate removed+added). Three strategies are available via
`--matching` (CLI) or the "Matching" dropdown (GUI):

- **`optimal` (default)** - finds the pairing with the smallest total
  centroid displacement across the whole group (the Hungarian/
  Kuhn-Munkres algorithm, via `scipy.optimize.linear_sum_assignment`).
  This matters on dense/repetitive drawings - a grid of identical
  bolt-holes, a repeated rebar pattern - where a cheaper heuristic can
  commit to a single close pair early and get stuck pairing everything
  else worse than necessary. For example, two entities that both moved
  up by 0.9 in lockstep: a cheapest-edge-first heuristic can end up
  pairing them "crossed" (one long, one short move, total 2.0) instead
  of the obviously-intended "both shifted up" (0.9 + 0.9 = 1.8 total) -
  `optimal` always finds the latter.
- **`greedy`** - the original heuristic: every candidate pair under
  `--max-move-distance` is sorted by distance ascending, then claimed
  cheapest-first. Kept for A/B comparison or as a workaround if a
  regression is ever suspected in the optimal path.
- **`none`** - skips pairing entirely: every leftover entity is
  reported straight as removed/added, and "modified" is always empty.
  Use this when you only care about additions/removals, not
  moves/edits - it's by far the cheapest option, since it does no
  candidate generation, no distance computation and no solving at all
  (`--max-move-distance` is ignored and never even resolved).

`--max-move-distance` means exactly the same thing in `optimal` and
`greedy`: a hard, real-unit pre-filter on which pairs are even
candidates. It is unaffected by the choice between those two.

Candidate pairs (old leftover, new leftover, within `--max-move-distance`)
are found with a KD-tree radius query (`scipy.spatial.cKDTree`) rather
than checking every old/new pair - cost scales with how many pairs are
actually nearby, not with `len(old) * len(new)`, which matters a lot on
a large drawing with thousands of leftover entities on one layer. This
applies to both `optimal` and `greedy` (`none` skips this step
altogether). The one case this can't help is
an explicit, unbounded `--max-move-distance` (`inf`, or a value so
large it covers the whole drawing) - then every pair genuinely is a
candidate and there's no way around examining all of them, so avoid
disabling the cutoff on a large, entity-dense drawing. If a (type,
layer) group is large enough for this to matter, dxfdiff prints a
warning (console/JSON `unbounded_groups_warnings`/GUI popup) naming the
group and its old x new pair count, rather than silently taking minutes
and gigabytes.

For performance, `optimal` first splits each group's *eligible* pairs
(old leftover, new leftover, within `--max-move-distance` of each
other) into independent connected components - solving each separately
is mathematically identical to solving the whole group at once, since
no eligible pair ever crosses two components. Only a single component
larger than `--optimal-match-limit` (default 500) falls back to greedy
for just that component, printing/reporting a warning naming the
affected group - the vast majority of real drawings never come close
to that threshold since exact-signature matching already removes
everything unchanged first.

### Language

The GUI is localized: **Russian by default**, with English available from
**Preferences > Language**. Switching applies immediately (menus, labels,
legend, summary, change list and status bar all update on the spot) and
the choice is remembered for next time in a small per-user settings file
(`%APPDATA%\dxfdiff\settings.json` on Windows, `~/.config/dxfdiff/settings.json`
on Linux/macOS).

## Library usage

```python
from dxfdiff.core import diff_documents
from dxfdiff.io_utils import load_document, save_document
from dxfdiff.render import build_diff_document, render_to_file

old_doc = load_document("old.dxf")  # also accepts .dwg
new_doc = load_document("new.dwg")

result = diff_documents(old_doc, new_doc, precision=4)
print(result.counts())  # {'unchanged': ..., 'removed': ..., 'added': ..., 'modified': ...}

diff_doc = build_diff_document(result, old_doc, new_doc)
save_document(diff_doc, "diff.dxf")  # or "diff.dwg"
render_to_file(diff_doc, "diff.png")
```

## Troubleshooting a lopsided diff

If a comparison reports something like "3700 removed, 3 added, 0
modified" for two drawings that should be nearly identical, that's a
**loading** problem, not a real diff - dxfdiff will print a warning
(console/JSON `warning` field/GUI popup) whenever one side has drastically
fewer comparable entities than the other. `result.totals()` /
`report["totals"]` show the raw old/new entity counts so you can confirm
this at a glance. Common causes, roughly in order of likelihood:

- **External references (xrefs).** If a file's geometry lives in an
  xref rather than directly in the drawing, and the xref target isn't
  resolvable during conversion/loading (e.g. the referenced file isn't
  next to the .dwg), that geometry won't show up at all. Bind/insert
  the xrefs, or point dxfdiff at the resolved/exported version of the
  file.
- **Content on a different layout.** dxfdiff only reads modelspace by
  default; enable `--include-paperspace` (CLI) or the "Include
  paperspace" checkbox (GUI) if the drawing keeps geometry on a
  paperspace layout.
- **A partial/failed DWG conversion.** Open the file directly in a CAD
  viewer to confirm it actually contains the expected geometry before
  assuming dxfdiff is at fault.

This is different from a change that's hidden *inside a block
definition* (see "Block references" above) - that shows up as a
plausible, balanced diff count, just missing the specific change; a
lopsided diff means large chunks of a file didn't load at all.

## Limitations

- Comparison operates on modelspace by default (`--include-paperspace`
  / the GUI's "Include paperspace" checkbox to also diff paperspace
  layouts).
- Block references (`INSERT`) are compared as atomic entities (name,
  position, rotation, scale) by default - their internal block
  definitions are not diffed separately unless `--explode-blocks` /
  "Explode blocks" is enabled (see "Block references" above).
- Complex entities without a dedicated geometric extractor (e.g.
  `HATCH`, `DIMENSION`) fall back to a bounding-box signature, which is
  coarser than a full geometric comparison. Use `--ignore-types
  HATCH,DIMENSION` to skip these entirely if you don't need them
  diffed at all.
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
