# ADR-0001: Publish dxfdiff on PyPI (renamed from dxfdiff-lean)

Status: Accepted
Date: 2026-12-23
Decided by: a.lepnuk (zunguzen)
Design document: docs/design/library-harness-split.md

## Context

The owner is splitting the Dxf_Diff_lean repository into a pure library and a private
harness repo (Archi_task). The old distribution path for the harness was a hand-built
portable bundle with vendored dependencies (now dropped; its builder script was lost).
The library already has PyPI-compatible packaging (setuptools, MIT, `ezdxf` dependency,
console script) and a stable public API used by the harness: `diff_documents`,
`build_diff_document`, `with_hidden_layers`, `load_document`, `save_document`.

Neither the upstream tool (NCD-CPD/Dxf_Diff) nor this fork was ever published: both
`dxfdiff` and `dxfdiff-lean` return 404 on PyPI (checked 2026-12-23). The owner wants
the plain name `dxfdiff` for the lean tool.

## Decision

Rename the distribution, import package and console script from `dxfdiff-lean` /
`dxfdiff_lean` to `dxfdiff`, and publish that on PyPI as the distribution channel. The
Archi_task harness installs it with pip (pinned version, editable local path during
development). The first upload happens only after an explicit go from the owner.

## Options considered

### A: Publish as `dxfdiff` (renamed now)
Pros: the natural name, free today; no `-lean` suffix to carry forever; nothing has
been published yet, so the rename breaks no one.
Cons: the rename touches every import, the packaging metadata and the docs; after the
first upload the name is committed - a further rename would mean a new package.

### B: Keep `dxfdiff-lean`
Pros: zero rename work; no ambiguity with the upstream clone on the local machine.
Cons: carries a historical suffix that means nothing to future users; loses the plain
name while it is free.

### C: Install from the git repo (`pip install git+https://...`) instead of PyPI
Pros: no PyPI account, no public listing.
Cons: no version pinning discipline, slower installs, repo must stay reachable; does
not solve the naming question.

## Consequences

- Becomes easier: deployment of the harness (plain venv + requirements.txt); library
  releases have a clear home; consumers outside the harness become possible.
- Becomes harder: public API changes now need version bumps and release notes
  (AGENTS.md release gate); a broken release is public; renaming again after the first
  upload is effectively impossible without a new package name.
- Import-path break (`dxfdiff_lean` -> `dxfdiff`) is absorbed in the same change: the
  only consumers are this repo's tests/examples and task.py (moving to Archi_task).
- Local machine: the upstream clone `D:\work\dev_hub\Dxf_Diff` owns the same
  distribution/command name; it is currently uninstalled and must stay uninstalled
  while this repo is installed as `dxfdiff`.
- PyPI name `dxfdiff` must still be free at upload time - re-check then; if taken,
  revisit with a new ADR.
- What would make us revisit this: the need for private distribution only (switch to a
  private index or git URL), or a name conflict discovered at upload time.
