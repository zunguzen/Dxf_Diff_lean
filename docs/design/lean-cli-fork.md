# Design: lean CLI fork of dxfdiff

## Problem

This fork (`Dxf_Diff_lean`) exists to power one script (`task.py`, untracked) that publishes
drawing-revision tasks: compare old/new `.dxf` files, archive the old file, and write the new
drawing with the diff on hidden `DIFF_*` layers. Upstream `dxfdiff` carries three features the
script never uses and never will:

1. the Tk GUI (`gui.py`) plus its translations (`i18n.py`);
2. "modified" entity detection — pairing leftover old/new entities via candidate generation,
   KD-tree queries and the Hungarian algorithm (`scipy`, `numpy`), with `--matching`,
   `--max-move-diff`, `--optimal-match-limit`, `oversized/unbounded group` warnings and the
   `DIFF_MODIFIED_OLD/NEW` layers;
3. PNG/SVG image rendering (`matplotlib`, `--png/--svg/--hide`).

`task.py` already passes `matching='none'`: every leftover is removed/added, never "modified".
Dropping these shrinks the dependency set to `ezdxf` alone and removes ~1/3 of the code and the
two environment-leaky `test_i18n` failures.

## Decisions (approved)

- Keep `cli.py` (`dxfdiff compare`) for manual checks; `--json` report and `--fail-on-diff` stay.
- Drop PNG/SVG rendering; `matplotlib` removed from dependencies. `--hide` goes away (it only
  affected images); `--hide-layers` stays (it controls exported DXF layers, used by task.py).
- Keep `report.py` (text/JSON), minus modified fields and matching-group warnings.
- `task.py` stays untracked (gitignored) but is updated locally to the new API.
- `requirements.txt` stays in the repo, synced to the new dependency set; `pyproject.toml`
  remains canonical.
- Diff statuses after the change: `unchanged`, `removed`, `added` — nothing else.
- Public API kept for task.py: `io_utils.load_document/save_document`,
  `core.diff_documents(precision, explode_blocks, ignore_layers, ignore_entity_types, ...)`,
  `render.build_diff_document(..., overlay=True, include_unchanged=False)`,
  `render.with_hidden_layers(doc, statuses)`.

## Slices (each commit keeps tests green)

1. **A — drop GUI:** delete `dxfdiff/gui.py`, `dxfdiff/i18n.py`, `tests/test_i18n.py`; remove the
   `gui` subcommand and the no-args-opens-GUI fallback from `cli.py`.
2. **B — drop modified end-to-end:** `core.DiffResult` = unchanged/removed/added (counts/totals/
   is_identical/lopsided_warning recomputed); delete the matching machinery and
   `matching`/`max_move_distance`/`optimal_match_limit` params; `render` drops
   `DIFF_MODIFIED_*` styles/branches; `report` drops modified fields and group warnings; `cli`
   drops the matching flags; remove `scipy`/`numpy` imports + `scipy` from deps; update tests.
3. **C — drop image rendering:** delete `render_to_file`/`render_to_axes`/`status_layer_filter`;
   `cli` drops `--png/--svg/--hide`; remove `matplotlib` from deps; update tests.
4. **D — docs/config:** README rewrite (CLI + library only), `requirements.txt` sync, AGENTS.md
   refresh, local `task.py` updated (no commit), sample artifacts gitignored.

## Acceptance checks

- `python -m pytest -q` green after every slice; no test references GUI, modified statuses,
  matching params, matplotlib or PNG/SVG.
- `pip install -e .` works with ezdxf-only runtime deps; `python -c "import dxfdiff.cli"`.
- Manual try: `python examples/generate_samples.py` then
  `dxfdiff compare examples/room_old.dxf examples/room_new.dxf -o examples/room_diff.dxf --json
  examples/room_diff.json --fail-on-diff` → summary without "modified", exit code 1, valid DXF.
- Overlay behavior preserved: export with `overlay=True` + `with_hidden_layers` → saved file
  shows the new drawing natively, removed/added only on hidden `DIFF_*` layers (task.py flow).
- `diff_documents(...)` no longer accepts `matching`; old call sites updated (task.py, tests,
  examples).
