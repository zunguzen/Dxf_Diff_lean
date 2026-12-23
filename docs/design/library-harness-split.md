# Library/harness split: dxfdiff on PyPI, harness in Archi_task

Status: Approved
Date: 2026-12-23
Decided by: a.lepnuk (zunguzen)
Related: docs/design/lean-cli-fork.md, ADR-0001

## Problem

This working tree mixes two concerns. Tracked: the `dxfdiff-lean` library (diff engine,
I/O, render, report, CLI) with tests and CI. Untracked: a site-specific task-issuing
harness - `task.py` (only copy lives inside `dist/dxfdiff-lean-portable/`), the
`Выдать задание.cmd` launcher, `слои.json`, the runtime journal, and the portable
bundle with vendored dependencies. The repo root doubles as the live deployment working
folder, so runtime data pollutes the library checkout.

Goals: this repo becomes a minimal library published on PyPI; the harness moves to the
new repo `D:\work\dev_hub\Archi_task`; the portable bundle is dropped (the harness
installs the library with pip); and the tool takes the plain name **`dxfdiff`** - the
upstream NCD-CPD/Dxf_Diff was never published anywhere, and neither was this fork
(`dxfdiff` and `dxfdiff-lean` both 404 on PyPI, checked 2026-12-23).

## Requirements

- The library renames to `dxfdiff`: distribution name, import package and console
  script. Public API function names (`diff_documents`, `build_diff_document`,
  `with_hidden_layers`, `load_document`, `save_document`) are unchanged.
- The harness lives in Archi_task, starts from the double-click launcher, and consumes
  `dxfdiff` via pip: PyPI in production, editable local install in development.
- The live working folder moves from this repo's root to the Archi_task checkout;
  runtime data (journal, issued files) stays untracked there.
- This repo ends up containing only library code, tests, docs, CI - no site-specific
  files, no build artifacts.

## Out of scope

- The actual PyPI upload (metadata prepared and verified locally; upload only on an
  explicit go - see ADR-0001).
- Any change to the library's diff behaviour or public API semantics.
- Upstream sync policy (unchanged, see AGENTS.md).

## Constraints

- Windows; PowerShell 5.1 has no `&&` (docs use separate commands).
- `.dwg` support needs the external ODA File Converter - unchanged, never tested in CI.
- The upstream clone `D:\work\dev_hub\Dxf_Diff` also has distribution/command
  `dxfdiff` (currently NOT installed on this machine - verified). While this repo is
  installed under that name, the upstream clone must stay uninstalled: both would write
  the same import package and console script.

## Decisions on open questions

| Question | Decision | Why |
| --- | --- | --- |
| Does the CLI stay in the library? | Yes | A PyPI package ships its own front door; the CLI is thin, tested, and the manual try-it. The harness never calls it. *(confirmed by owner 2026-12-23)* |
| Tool name | `dxfdiff` (was `dxfdiff-lean`): distribution, import package, command | Upstream never published; name verified free (404 on PyPI); rename is free now, impossible after first upload - ADR-0001 |
| How does the harness get the library? | pip install (PyPI prod / `pip install -e` dev); requirements.txt pins the version | Portability dropped by owner; PyPI planned (ADR-0001) |
| requirements.txt before first upload | Points at the local editable path; flips to the PyPI pin (`dxfdiff==0.1.*`) at the first release | The launcher must work before anything is published |
| Launcher runtime | `Выдать задание.cmd` auto-creates `.venv` on first run and installs from requirements.txt | Keeps the double-click workflow without a portable bundle |
| task.py source of truth | `dist/dxfdiff-lean-portable/task.py` - the only copy in existence | *(confirmed current by owner 2026-12-23)* |
| Repo / folder rename | GitHub repo rename (with redirects) and local folder rename: optional, at publish time or after - not needed for the split | Cosmetic; avoids path churn mid-work |

## Alternatives considered

| | A: split + rename to `dxfdiff`, CLI kept, pip dependency | B: CLI moves to harness too | C: keep `dxfdiff-lean` name + portable bundle |
| --- | --- | --- | --- |
| Idea | `dxfdiff` on PyPI; harness pip-installs it | Pure import-only library | No-install vendored bundle, `-lean` suffix kept |
| Complexity | Low-medium: files move, one code-wide rename | Medium: public API removal, README/CI/try-it rework | Medium: rewrite lost make_portable.py, sync copies |
| Fits design principles | Yes: layers unchanged, harness depends only on the public API | Partial: library loses its interface layer | No: duplicated package copies |
| Cost and risk | Low (name free; nothing published yet) | Medium (API break for nothing gained) | Medium (drift between copies, `-lean` forever) |
| Effort | Small | Large | Medium |

**Chosen:** A, per the owner's direction ("clean all unneeded for library", "drop
portability, publish on pip", "rename tool to dxfdiff").

## Design

This repo (library) - module responsibilities unchanged, package renamed:

- `dxfdiff/` (renamed from `dxfdiff_lean/` via `git mv`): `core` (pure diff engine),
  `io_utils` (all CAD I/O incl. DWG->DXF via ODA), `render` (diff DXF building, layer
  visibility), `report` (text/JSON), `cli` (argparse + orchestration; console script
  `dxfdiff`).
- Rename touchpoints: `pyproject.toml` (name, script, package find), all `import
  dxfdiff_lean` in `cli.py` / tests / examples, `README.md`, `AGENTS.md` (including the
  inverted two-checkouts gotcha), reinstall the editable install.
- `tests/`, `examples/generate_samples.py` (try-it), CI, this docs tree.
- Removed: `requirements.txt` (duplicates pyproject), `dist/`, `*.egg-info`, all
  site-specific root files.

Archi_task (harness) layout:

```
Archi_task/
  task.py               ← moved from dist bundle; imports become dxfdiff.*; default
                          working folder becomes the script's own folder (was parents[1])
  Выдать задание.cmd    ← launcher: auto-venv + pip install, then runs task.py
  слои.json             ← tracked default layer config (task.py falls back if missing)
  requirements.txt      ← dxfdiff pin (PyPI); pre-publish: local editable path
  AGENTS.md             ← filled from the local template
  .gitignore            ← .venv/, журнал_выдачи_заданий.log, issued .dxf/.dwg files
  docs/                 ← short deploy/usage notes
```

Launcher sketch (replaces the portable machinery; same TASK_ROOT / TASK_WORK_DIR
overrides as today):

```
if not exist .venv\Scripts\python.exe:
    python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -X utf8 task.py <args>
pause on error
```

task.py environment detection changes: `cd` default becomes `script_dir` (task.py now
sits in the working folder, not two levels under it); `task_root` default stays
`cd.parents[2]` (same depth as today, resolves to the same drive root). `run-task.cmd`,
`dxfdiff-lean.cmd`, `vendor/` and the Python-version pin die with the bundle.

Dev loop: `pip install -e D:\work\dev_hub\Dxf_Diff_lean` into Archi_task's `.venv`
replaces the requirements pin while developing the library (path updates if the local
folder is ever renamed).

## Consequences

- Load and failure: unchanged diff engine; the launcher now needs network access (or a
  local editable install) for the first `pip install`; later runs are offline. A failed
  install shows a clear error and pauses.
- Cost: none (PyPI free tier).
- Security and privacy: publishing makes the library source public (MIT, no secrets
  tracked - verified). The harness repo stays private; it never gets published.
- Rename blast radius: the import path `dxfdiff_lean` breaks, but the only consumers
  are this repo's own tests/examples and `task.py` - all updated in the same change.
  Nothing was ever published, so there is no external breakage. After the first PyPI
  upload this rename becomes impossible without a new package name - ADR-0001.
- Local machine: the upstream clone owns the same distribution name `dxfdiff`; it is
  currently uninstalled and must stay so while this repo is installed.
- Becomes easier: no stale package copies in a bundle; the harness always installs a
  pinned, known library version; library and harness evolve independently.
- Becomes harder: a PyPI release now implies semver discipline for the public API; the
  live deployment depends on the venv surviving (recreated by the launcher).
- **Hard to reverse:** PyPI publication under the name `dxfdiff` (public API
  expectations) - see ADR-0001. The repo split and the rename itself are reversible via
  git history until the first upload.
- Assumptions: `dist/dxfdiff-lean-portable/task.py` is the current harness version (to
  confirm with the owner); PyPI name `dxfdiff` stays free until upload (verified
  2026-12-23; re-check at upload time).

## Slices

1. [x] Rename to `dxfdiff` in this repo (branch `refactor/rename-to-dxfdiff`): `git mv`
       the package, pyproject, all imports in cli/tests/examples, README, AGENTS.md
       (inverted two-checkouts gotcha), reinstall editable, `python -m pytest -q`
       green, CLI smoke `dxfdiff compare examples/room_old.dxf examples/room_new.dxf`.
2. [x] Archi_task skeleton (branch `feature/library-split`): AGENTS.md, .gitignore,
       task.py (renamed imports + `cd` fix), слои.json, requirements.txt (editable
       pre-publish path), new launcher; verified end-to-end on a sandbox copy of the
       working-folder structure (issue + no-op + launcher path); the real working folder
       is switched in slice 5.
3. [x] Tracked cleanup in this repo: delete
       `requirements.txt`; .gitignore trim; AGENTS.md split notes (harness pointer,
       release = PyPI). Site-specific files stay in the root until slice 5 - the live
       deployment still runs from here.
4. [x] PyPI readiness: pyproject metadata review, `python -m build`, install the wheel
       into a scratch venv, run CLI + library smoke checks. Upload itself only on an
       explicit go; after upload, flip Archi_task's requirements.txt to the PyPI pin.
5. [ ] Switch the live deployment (in progress): journal + the five live `АР_ПЛН_*.dwg`
       working files moved to the Archi_task checkout; folder structure now configurable
       via Archi_task's `папки.json` (env `TASK_ROOT` > file > old default - verified on
       sandboxes, incl. the graceful bad-JSON fallback); the old portable bundle is
       deliberately RETAINED in this repo's root as fallback until the first successful
       real issue runs from Archi_task (owner's decision) - the root cleanup (delete
       `dist/`, root launcher, `слои.json`, drop the temporary .gitignore block) happens
       after that, with the owner's go.

## Changes during implementation

- 2026-12-23, slice 5 (partial, per owner's answers): folder-structure settings added to
  the harness (`папки.json` - same pattern as `слои.json`; env override preserved for
  testing; precedence env > file > default, verified twice on sandboxes); the real
  `задани*` folder is currently nowhere on D:\ (today's journal entries were the owner's
  test session) - the owner will point `папки.json` at the real structure when it exists;
  5 live `АР_ПЛН_*.dwg` moved from D:\ root into the Archi_task working folder; old
  bundle kept in this root as fallback ("keep for now") - deletion deferred.
- 2026-12-23, post-slice-4: CI matrix and classifiers extended to 3.13-3.15 (latest
  stable Python; 3.16 is not released yet). `requires-python = ">=3.9"` was already
  open-ended, so no install was ever blocked; 3.14 is additionally verified locally
  (this machine runs 3.14.6).
- 2026-12-23, slice 4: build output goes to a temp dir, not `dist/` - the repo's `dist/` holds
  the live portable bundle until slice 5. The first wheel-test import "failed" by resolving
  to the repo checkout - cwd shadowing (`python -c` puts the cwd first on sys.path); from a
  neutral directory the venv install resolves correctly. Release tooling (build, twine) is
  installed ad hoc, not pinned as project dependencies; the wheel/sdist were verified with
  `twine check` plus a scratch-venv install and CLI smoke.
- 2026-12-23, slice 3: done on the existing `refactor/rename-to-dxfdiff` branch instead of a
  separate `refactor/library-only` branch - one library-side branch/PR for the whole split
  (global rule: one branch/PR per job); Archi_task keeps its own branch. The .gitignore also
  gained machine-checked guards for the site files still in the root (the slice-1 `git add -A`
  trap), to be removed with the whole block in slice 5.
- 2026-12-23, slice 2: sandbox verification only (TASK_WORK_DIR/TASK_ROOT overrides on a
  throwaway structure) - the live folder stays on the old bundle until slice 5, so
  nothing user-visible changed yet. Verification found and fixed a wrong sentence in
  docs/deploy.md: the issued file carries DIFF_ADDED/DIFF_REMOVED turned off by default
  (clean drawing opens; layers are toggled to review), not "visible". Archi_task has no
  git remote configured yet - commits are local only until the owner adds one.
- 2026-12-23, slice 1: a first `git add -A` accidentally staged the untracked site-specific
  root files (`Выдать задание.cmd`, `слои.json`); fixed by unstaging and amending before
  push, and a known-gotcha against `git add -A`/`git add .` from the root was added to
  AGENTS.md (root hosts the live deployment until slice 5).
