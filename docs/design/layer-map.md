# layer_map — layer normalization in the diff signature

Status: **Draft — awaiting approval** (2026-12-25). A small additive library
change, decided with the owner 2026-12-23 ("diffstat by layer" follow-up);
cleanest to land **before the first PyPI upload** (public API addition).

## Problem

Comparing drawings across vocabulary drift (the architect renames/splits
layers between issues) produces massive false diffs: the layer is part of the
entity signature, so a renamed layer turns every entity into a removed+added
pair. ArchiTask currently works around this by pre-flattening both documents
(mutating copies; the old side is flattened only for comparison and restored
afterwards) — document mutation, restore bookkeeping, and the old side still
carries contract names.

## Proposal

`diff_documents(..., layer_map=None)` where `layer_map` is a
`Callable[[str], str]` applied to the layer when building the entity
signature:

```
signature = (dxftype, layer, key)          # today
signature = (dxftype, layer_map(layer), key)   # with layer_map
```

**Documents are not modified** — entities keep their original layers
everywhere; only the comparison key is mapped. Both sides go through the same
function, so a renamed layer compares as *unchanged*: symmetric vocabulary,
no false pairs, no mutation, no restore.

## Consumers

1. **ArchiTask publish flow**: old (published, contract names) vs new (raw
   architect export), the map derived from the site standard — replaces the
   flatten/restore dance inside `build_export`; the output-side restyling
   becomes dxflint's job (`dxflint.apply_to_document`).
2. **The planned diffstat-by-layer follow-up** (per-layer change counts from
   the same map): one standard file, two consumers.

## API and compatibility

- additive optional kwarg on the public API — backward compatible;
  counts as a public API addition → version bump at release
- `render` / `report` unchanged: entities keep their layers, `DIFF_*`
  layers and counts behave as today
- the map is one call per entity per side — O(n), a dict-lookup closure in
  practice; negligible at 5k–100k entities
- what the map does with unknown names is the caller's decision (ArchiTask's
  closure maps unknowns to `0` per its standard); the library just calls it

## Acceptance checks

- two documents differing only by a layer rename: with `layer_map` — all
  unchanged; without — removed+added pairs (today's behavior, unchanged)
- `layer_map` + existing `ignore_layers`/`ignore_entity_types` compose
- output documents keep original entity layers (no mutation of inputs)
- 90+ existing tests stay green; new tests for the above

## Slice

1. [ ] `core.diff_documents(layer_map=...)` + tests (the whole change; the
       consumer wiring lives in ArchiTask/dxflint, not here)
