# Project: Dxf_Diff_lean

## Overview and stack
- Lean fork of [NCD-CPD/Dxf_Diff](https://github.com/NCD-CPD/Dxf_Diff) (`dxfdiff-lean`): a diff tool for
  CAD drawings. It compares two `.dxf`/`.dwg` files and classifies every entity as
  **unchanged / removed / added** (no "modified" pairing - a moved or re-texted entity is a
  removed+added pair), then exports a color-coded diff DXF and/or a JSON report. Used as a
  **CLI/library tool inside scripts** (exit code 1 via `--fail-on-diff` acts as a gate); the Tk
  GUI, PNG/SVG image rendering and the scipy-based matching machinery from upstream are
  deliberately removed (see `docs/design/lean-cli-fork.md`).
- Stack: Python 3.9+, setuptools; runtime dep `ezdxf` **only** (matplotlib/scipy dropped);
  dev dep `pytest`. Console script: `dxfdiff-lean` -> `dxfdiff_lean.cli:main` (distribution: `dxfdiff-lean`).
  Optional external tool: ODA File Converter (needed only for `.dwg` input/output).

## Commands
<!-- Windows PowerShell 5.1 friendly: no `&&` - run commands separately. -->
- Install (editable, with dev deps): `pip install -e ".[dev]"`
- Check (mirrors CI, stops at first failure): `python -m pytest -q`
- Fast check: `python -m pytest tests/test_core.py -q`
- Run (dev): `dxfdiff-lean compare <old.dxf> <new.dxf> -o diff.dxf --json report.json --fail-on-diff`
- Try it: `python examples/generate_samples.py`, then
  `dxfdiff-lean compare examples/room_old.dxf examples/room_new.dxf -o examples/room_diff.dxf --json examples/room_diff.json --fail-on-diff`
  (prints a summary; exit code 1 = the drawings differ; `dxfdiff-lean compare -h` lists all options)
- Build: not needed for local use; `pip install -e .` is the install. `python -m build` for a wheel if ever needed.

## Definition of done
- Check command passes; report exact command, pass/fail line and errors.
- `housekeeping` short pass run; findings fixed in scope or reported.
- User-visible changes tried with the try-it command above (or the specific CLI flags touched); report tried / not tried and why.
- Behaviour change: nearest test added or updated in `tests/`; no test weakened or deleted.
- CLI behaviour change (flags, exit codes, output format): update the matching section in `README.md`.
- Unrelated findings became issues (or listed in final answer), not part of this diff.

## Profile and change tiers
- Profile: `solo-lean`
- Small (bug fix, one module): issue/description -> tests -> commit on a short-lived branch.
- Medium (feature across modules): one design/plan doc in `docs/design/` (problem, chosen approach, acceptance checks, slices); no separate `intent`/`spec`/`plan` files.
- Hard-to-reverse (new data model, external service, hosting, public API): `design-first` full mode -> design doc + ADR + explicit approval before code. Note: the CLI surface and the library API (`diff_documents` / `build_diff_document` / `with_hidden_layers` / `load_document` / `save_document`) *is* the public API for scripts - treat changing it as at least Medium.

## Layout and architecture
- Layout, user-facing: the repo root is the working folder - it holds only the double-click entrance `Выдать задание.cmd`, the working `.dxf`/`.dwg` files and the log; all machinery lives in `dist/dxfdiff-lean-portable/` (package + vendored deps + `task.py` + `run-task.cmd` + `dxfdiff-lean.cmd`, untracked).
- Source layout: `dxfdiff_lean/` (package), `tests/` (pytest, one file per module), `examples/` (sample generator), `README.md` (user docs), `docs/design/` (design docs).
- Layers, lowest first: `core` (pure diff engine) -> `io_utils` / `render` / `report` -> `cli`.
- `dxfdiff_lean/core.py` holds the diff engine (entity signatures, exact-signature matching only). It must stay free of file I/O and CLI concerns.
- All document reading/saving (incl. DWG<->DXF conversion via ODA) goes through `dxfdiff_lean/io_utils.py` - other modules don't open CAD files directly.
- `dxfdiff_lean/cli.py` is argparse + orchestration only. `dxfdiff_lean/render.py` builds the diff DXF document (default minimal / `--overlay` full-new-file modes) and layer visibility helpers; `dxfdiff_lean/report.py` builds text/JSON output.
- Do not reintroduce "modified"-entity pairing, GUI code or image rendering without asking first - they were deliberately removed (design doc above).
- Checked by: `python -m pytest -q`. Design docs: `docs/design/`.

## Security and approvals
- Sensitive areas: none (pure local file processing; no network, no secrets).
- Input files are never modified (non-destructive: block exploding uses `virtual_entities()`); keep it that way - any feature that writes to the input files needs explicit approval.
- Do not touch: `LICENSE`, upstream history. Regenerate samples with `python examples/generate_samples.py`.

## Git, review and release gates
- Fork layout: `origin` = this fork (`zunguzen/Dxf_Diff_lean`), `upstream` = `NCD-CPD/Dxf_Diff`. Default branch: `main`; merge: squash.
- Branches: `feature|fix|refactor|docs|chore/<name>` from `main`, short-lived, one branch/PR per job.
- Upstream sync is deliberate and rare: this fork deleted ~1/3 of upstream's code (GUI, matching, rendering), so upstream merges need manual translation - take specific fixes, not bulk merges.
- Review gate: I review and try before merge (solo default). Merge gate: CI green + behaviour changes re-tried.
- Release: never unasked. For scripts, "release" = an installed version; propose a version bump and note user-visible CLI changes before publishing/tagging.

## Known gotchas
- Two checkouts share one machine: `D:\work\dev_hub\Dxf_Diff` (upstream clone, distribution `dxfdiff`, command `dxfdiff`) and this repo (distribution `dxfdiff-lean`, command `dxfdiff-lean`). The names no longer collide - both editable installs can coexist. Check which one a command/script uses with `python -c "import dxfdiff_lean; print(dxfdiff_lean.__file__)"` (run from outside both folders).
- Use `python -m pytest`, not bare `pytest` (Windows: the console script isn't reliably on PATH).
- `task.py` is intentionally untracked (gitignored, lives inside `dist/dxfdiff-lean-portable/`) - it's the site-specific consumer script; keep it working against the library API when the API changes, but don't commit it unless asked. The working folder is set by `Выдать задание.cmd` (`TASK_WORK_DIR` = its own folder - where the drawings live); the задание-folder root defaults to three levels above that (`TASK_ROOT` env var to override).
- `.dwg` input/output silently requires the external ODA File Converter on PATH; without it you get a clear error - fine for a script to surface, but don't build tests on `.dwg` paths (CI has no ODA).
- `dxfdiff-lean` with no arguments prints help and exits 1 (upstream opened the GUI - that behavior is gone).
