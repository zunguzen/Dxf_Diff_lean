# Project: Dxf_Diff_lean

## Overview and stack
- Lean fork of [NCD-CPD/Dxf_Diff](https://github.com/NCD-CPD/Dxf_Diff) (`dxfdiff`): a diff tool for
  CAD drawings. It compares two `.dxf`/`.dwg` files and classifies every entity as
  unchanged/removed/added/modified, then exports a color-coded diff DXF, a PNG/SVG image and/or a
  JSON report. Used here as a **CLI tool inside scripts** (exit code 1 via `--fail-on-diff` acts as
  a gate); the Tk GUI that upstream also ships is not this fork's product.
- Stack: Python 3.9+, setuptools; runtime deps `ezdxf`, `matplotlib`, `scipy` (numpy comes
  transitively); dev dep `pytest`. Console script: `dxfdiff` -> `dxfdiff.cli:main`.
  Optional external tool: ODA File Converter (needed only for `.dwg` input/output).

## Commands
<!-- Windows PowerShell 5.1 friendly: no `&&` - run commands separately. -->
- Install (editable, with dev deps): `pip install -e ".[dev]"`
- Check (mirrors CI, stops at first failure): `python -m pytest -q`
- Fast check: `python -m pytest tests/test_core.py -q`
- Run (dev): `dxfdiff compare <old.dxf> <new.dxf> -o diff.dxf --png diff.png --json report.json --fail-on-diff`
- Try it: `python examples/generate_samples.py`, then
  `dxfdiff compare examples/room_old.dxf examples/room_new.dxf --png examples/room_diff.png --json examples/room_diff.json --fail-on-diff`
  (prints a summary; exit code 1 = the drawings differ; `dxfdiff compare -h` lists all options)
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
- Hard-to-reverse (new data model, external service, hosting, public API): `design-first` full mode -> design doc + ADR + explicit approval before code. Note: the CLI surface (flags, exit codes, JSON report fields) *is* the public API for scripts - treat changing it as at least Medium.

## Layout and architecture
- Layout: `dxfdiff/` (package), `tests/` (pytest, one file per module), `examples/` (sample generator), `README.md` (full user docs - the canonical reference for flags and behaviour).
- Layers, lowest first: `core` (pure diff engine) -> `io_utils` / `render` / `report` -> `cli`.
- `dxfdiff/core.py` holds the diff engine (entity signatures, exact matching, greedy/optimal pairing via scipy). It must stay free of file I/O and CLI/GUI concerns.
- All document reading/saving (incl. DWG<->DXF conversion via ODA) goes through `dxfdiff/io_utils.py` - other modules don't open CAD files directly.
- `dxfdiff/cli.py` is argparse + orchestration only; parsing, calling the modules above, and printing results. `dxfdiff/render.py` builds the diff DXF document and renders PNG/SVG; `dxfdiff/report.py` builds text/JSON output.
- `dxfdiff/gui.py` + `dxfdiff/i18n.py`: upstream's Tk GUI and its translations. Out of scope for this fork - don't extend them; keep changes to them minimal (upstream-sync only).
- Checked by: `python -m pytest -q`. Design docs: `docs/design/`. No architecture test yet.

## Security and approvals
- Sensitive areas: none (pure local file processing; no network, no secrets).
- Input files are never modified (non-destructive: block exploding uses `virtual_entities()`); keep it that way - any feature that writes to the input files needs explicit approval.
- Do not touch: `LICENSE`, upstream history. Regenerate samples with `python examples/generate_samples.py`.

## Git, review and release gates
- Fork layout: `origin` = this fork (`zunguzen/Dxf_Diff`), `upstream` = `NCD-CPD/Dxf_Diff`. Default branch: `main`; merge: squash.
- Branches: `feature|fix|refactor|docs|chore/<name>` from `main`, short-lived, one branch/PR per job.
- Upstream sync is deliberate, not automatic: only pull `upstream/main` when a specific upstream fix is wanted; merge it as its own reviewed change. Don't chase every upstream feature (GUI work especially).
- Review gate: I review and try before merge (solo default). Merge gate: CI green + behaviour changes re-tried.
- Release: never unasked. For scripts, "release" = an installed version; propose a version bump and note user-visible CLI changes before publishing/tagging.

## Known gotchas
- `tests/test_i18n.py` (2 tests) fails on machines that have run the GUI with language `en`, because it reads the real per-user settings file `%APPDATA%\dxfdiff\settings.json` instead of an isolated one. Expected result on a clean machine: all pass. See `dxfdiff/i18n.py`.
- `requirements.txt` drifts from `pyproject.toml` (missing `scipy`, no dev extra) - `pyproject.toml` is canonical; don't "fix" installs by editing `requirements.txt`.
- Use `python -m pytest`, not bare `pytest` (Windows: the console script isn't reliably on PATH).
- `dxfdiff` needs an editable install of this checkout (`pip install -e .`) - stale installs elsewhere on the machine shadow the local code. Check with `python -c "import dxfdiff; print(dxfdiff.__file__)"`.
- `.dwg` input/output silently requires the external ODA File Converter on PATH; without it you get a clear error - fine for a script to surface, but don't build tests on `.dwg` paths (CI has no ODA).
- Optimal matching uses `scipy` but `requirements.txt` doesn't list it - if you install from `requirements.txt`, `--matching optimal` (the default) breaks. Use `pip install -e .` instead. See `dxfdiff/core.py`.
