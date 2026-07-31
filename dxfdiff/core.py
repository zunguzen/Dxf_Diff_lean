"""Entity extraction, signature computation and diffing for DXF drawings.

The overall approach mirrors a text/word diff, but operates on an
unordered collection of geometric entities instead of lines of text:

1. Every entity is reduced to a rounded, hashable "signature" that
   captures its geometry, text content and layer, but ignores
   volatile bookkeeping fields such as DXF handles.
2. Entities with an identical signature present in both drawings are
   considered *unchanged* (multiset matching, so duplicates are
   handled correctly).
3. Whatever signatures are left over are grouped by (dxftype, layer)
   and greedily paired by nearest centroid distance to detect
   *modified* entities (e.g. a line that moved or a text whose
   content changed).
4. Anything that still has no partner is *removed* (only in the old
   drawing) or *added* (only in the new drawing).
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Optional

import ezdxf
import numpy as np
from ezdxf import bbox
from ezdxf.document import Drawing
from ezdxf.entities import DXFEntity
from scipy.optimize import linear_sum_assignment
from scipy.spatial import cKDTree

# Entity types we know how to build a precise geometric signature for.
# Anything else falls back to a bounding-box based signature.
_DEFAULT_IGNORED_TYPES = {"VIEWPORT", "ACAD_TABLE"}

# When max_move_distance isn't given explicitly, cap "modified" pairing
# to this fraction of the overall drawing's bounding-box diagonal. This
# stops e.g. an unrelated removed window and an added partition wall on
# the same layer from being greedily paired up as a single "modified"
# entity just because nothing else on that layer was left over.
AUTO_MATCH_RATIO = 0.1

# Above this many entities in a single connected component of the
# eligibility graph (see _match_group_optimal), fall back to greedy
# matching for that component instead of solving it exactly, since exact
# (Hungarian) solving is O(k^3) and can get slow for a single huge,
# densely-interconnected component (e.g. a giant bolt-hole grid where
# nearly everything is near everything else).
DEFAULT_OPTIMAL_MATCH_LIMIT = 500

# When max_move_distance is disabled entirely (None or non-finite), candidate
# generation can't use a spatial index (see _generate_candidates) and falls
# back to examining every old x new pair - a group whose old_count * new_count
# exceeds this is worth flagging, since that fallback is the one case where
# candidate generation is still O(n*m) in time and memory.
UNBOUNDED_GROUP_WARN_THRESHOLD = 100_000

# Multiplier applied to the largest real (eligible) cost within a
# component to build a placeholder cost for cells that aren't eligible
# (out of range) - large enough that the solver never prefers an
# ineligible pair over a real one, without depending on the drawing's
# absolute coordinate scale.
_PLACEHOLDER_MULTIPLIER = 1000.0


def _round_point(point, ndigits: int) -> tuple:
    return tuple(round(float(c), ndigits) for c in point)


def _round_num(value, ndigits: int) -> float:
    return round(float(value), ndigits)


def _fallback_signature(entity: DXFEntity, ndigits: int):
    """Bounding-box based signature used for entity types without a
    dedicated geometric extractor (e.g. HATCH, DIMENSION, SOLID)."""
    try:
        box = bbox.extents([entity], fast=True)
    except Exception:
        box = None
    if box is not None and box.has_data:
        return ("bbox", _round_point(box.extmin, ndigits), _round_point(box.extmax, ndigits))
    return ("no-geometry",)


def entity_signature(entity: DXFEntity, ndigits: int = 4):
    """Build a hashable, order-independent signature describing an
    entity's geometry, ignoring handles and other bookkeeping data."""
    dxftype = entity.dxftype()
    layer = entity.dxf.layer

    try:
        if dxftype == "LINE":
            key = (
                _round_point(entity.dxf.start, ndigits),
                _round_point(entity.dxf.end, ndigits),
            )
        elif dxftype == "CIRCLE":
            key = (
                _round_point(entity.dxf.center, ndigits),
                _round_num(entity.dxf.radius, ndigits),
            )
        elif dxftype == "ARC":
            key = (
                _round_point(entity.dxf.center, ndigits),
                _round_num(entity.dxf.radius, ndigits),
                _round_num(entity.dxf.start_angle, ndigits),
                _round_num(entity.dxf.end_angle, ndigits),
            )
        elif dxftype == "LWPOLYLINE":
            pts = tuple(
                (round(p[0], ndigits), round(p[1], ndigits), round(p[4], ndigits))
                for p in entity.get_points()
            )
            key = (pts, bool(entity.closed))
        elif dxftype == "POLYLINE":
            pts = tuple(_round_point(v.dxf.location, ndigits) for v in entity.vertices)
            key = (pts, bool(entity.is_closed))
        elif dxftype == "POINT":
            key = (_round_point(entity.dxf.location, ndigits),)
        elif dxftype == "TEXT":
            key = (
                entity.dxf.text,
                _round_point(entity.dxf.insert, ndigits),
                _round_num(entity.dxf.height, ndigits),
                _round_num(getattr(entity.dxf, "rotation", 0.0), ndigits),
            )
        elif dxftype == "MTEXT":
            key = (
                entity.plain_text(),
                _round_point(entity.dxf.insert, ndigits),
                _round_num(entity.dxf.char_height, ndigits),
            )
        elif dxftype == "INSERT":
            key = (
                entity.dxf.name,
                _round_point(entity.dxf.insert, ndigits),
                _round_num(entity.dxf.rotation, ndigits),
                _round_num(entity.dxf.xscale, ndigits),
                _round_num(entity.dxf.yscale, ndigits),
            )
        elif dxftype == "ELLIPSE":
            key = (
                _round_point(entity.dxf.center, ndigits),
                _round_point(entity.dxf.major_axis, ndigits),
                _round_num(entity.dxf.ratio, ndigits),
                _round_num(entity.dxf.start_param, ndigits),
                _round_num(entity.dxf.end_param, ndigits),
            )
        elif dxftype == "SPLINE":
            key = tuple(_round_point(p, ndigits) for p in entity.control_points)
        elif dxftype in ("SOLID", "3DFACE", "TRACE"):
            pts = []
            for name in ("vtx0", "vtx1", "vtx2", "vtx3"):
                if entity.dxf.hasattr(name):
                    pts.append(_round_point(entity.dxf.get(name), ndigits))
            key = tuple(pts)
        else:
            key = _fallback_signature(entity, ndigits)
    except Exception:
        key = _fallback_signature(entity, ndigits)

    return (dxftype, layer, key)


def entity_center(entity: DXFEntity) -> tuple:
    """Representative point used to pair up entities as 'modified'.

    Prefers each entity's stable anchor point (insertion point, center,
    ...) over its bounding-box center: for TEXT/MTEXT in particular the
    bbox center shifts noticeably when the string length changes, which
    would otherwise make a pure content edit look like a large move.
    """
    dxftype = entity.dxftype()
    try:
        if dxftype in ("TEXT", "INSERT", "MTEXT"):
            p = entity.dxf.insert
            return (p.x, p.y, p.z)
        if dxftype in ("CIRCLE", "ARC", "ELLIPSE"):
            p = entity.dxf.center
            return (p.x, p.y, p.z)
        if dxftype == "POINT":
            p = entity.dxf.location
            return (p.x, p.y, p.z)
    except Exception:
        pass
    try:
        box = bbox.extents([entity], fast=True)
        if box.has_data:
            c = box.center
            return (c.x, c.y, c.z)
    except Exception:
        pass
    return (0.0, 0.0, 0.0)


@dataclass
class DiffResult:
    unchanged: list = field(default_factory=list)  # list[(old, new)]
    removed: list = field(default_factory=list)  # list[old]
    added: list = field(default_factory=list)  # list[new]
    modified: list = field(default_factory=list)  # list[(old, new)]
    oversized_groups: list = field(default_factory=list)  # list[(dxftype, layer, size)]
    unbounded_groups: list = field(
        default_factory=list
    )  # list[(dxftype, layer, old_count, new_count)]

    def counts(self) -> dict:
        return {
            "unchanged": len(self.unchanged),
            "removed": len(self.removed),
            "added": len(self.added),
            "modified": len(self.modified),
        }

    def totals(self) -> dict:
        """Total compared-entity count on each side (unchanged + that
        side's own removed/added + modified). Useful to sanity-check a
        load: e.g. if `new` is a tiny fraction of `old`, the new file
        likely failed to convert/load fully (missing xrefs, entities
        left in a different layout, DWG conversion truncation, ...)
        rather than the drawing actually losing that much content."""
        unchanged = len(self.unchanged)
        modified = len(self.modified)
        return {
            "old": unchanged + len(self.removed) + modified,
            "new": unchanged + len(self.added) + modified,
        }

    @property
    def is_identical(self) -> bool:
        return not (self.removed or self.added or self.modified)

    def lopsided_warning(self, ratio_threshold: float = 0.1):
        """Flag a suspicious old/new entity-count imbalance that more
        likely indicates one file failed to load fully (missing xrefs,
        content sitting in a different layout, a partial/failed DWG
        conversion, ...) than an actual massive drawing change.

        Returns (kind, kwargs) for a caller to render in its own
        language/words - kind is "zero" (one side has no comparable
        entities at all) or "ratio" (one side is a small fraction of
        the other) - or None if the load looks sane.
        """
        totals = self.totals()
        old_n, new_n = totals["old"], totals["new"]
        if old_n == 0 and new_n == 0:
            return None
        if old_n == 0 or new_n == 0:
            return ("zero", {"old": old_n, "new": new_n})
        ratio = min(old_n, new_n) / max(old_n, new_n)
        if ratio < ratio_threshold:
            return ("ratio", {"old": old_n, "new": new_n, "ratio": round(ratio * 100)})
        return None


def _explode_insert(entity, effective_layer=None):
    """Recursively yield an INSERT's transformed content instead of the
    INSERT itself, using ezdxf's non-destructive virtual_entities() (the
    source document/block definitions are never modified).

    Entities left on layer "0" inside a block conventionally "float" to
    whatever layer the containing INSERT is on (nested to the outermost
    still-in-force layer), so that's propagated here too - otherwise
    --layers/--ignore-layers filtering on the effective layer would
    silently miss them.
    """
    parent_layer = effective_layer if effective_layer is not None else entity.dxf.layer
    try:
        children = list(entity.virtual_entities())
    except Exception:
        yield entity  # exploding unsupported/failed: fall back to the atomic INSERT
        return
    for child in children:
        if child.dxf.hasattr("layer") and child.dxf.layer == "0":
            child.dxf.layer = parent_layer
        if child.dxftype() == "INSERT":
            yield from _explode_insert(child, effective_layer=parent_layer)
        else:
            yield child


def extract_entities(
    doc: Drawing,
    layers: Optional[Iterable[str]] = None,
    ignore_layers: Optional[Iterable[str]] = None,
    entity_types: Optional[Iterable[str]] = None,
    include_paperspace: bool = False,
    explode_blocks: bool = False,
    ignore_entity_types: Optional[Iterable[str]] = None,
) -> list:
    """Flatten modelspace (and optionally paperspace layouts) into a
    plain list of entities, applying optional layer/type filters.

    explode_blocks replaces each INSERT (block reference) with its
    transformed constituent geometry instead of comparing it as a
    single atomic entity - block references only match as "unchanged"/
    "modified" if the referenced block, insertion point, rotation and
    scale are all the same, so a change purely inside a block's
    definition is otherwise invisible to the diff.
    """
    layers_set = {l.upper() for l in layers} if layers else None
    ignore_set = {l.upper() for l in ignore_layers} if ignore_layers else None
    types_set = {t.upper() for t in entity_types} if entity_types else None
    ignore_types_set = {t.upper() for t in ignore_entity_types} if ignore_entity_types else None

    spaces = [doc.modelspace()]
    if include_paperspace:
        for layout in doc.layouts:
            if layout.is_any_paperspace:
                spaces.append(layout)

    entities = []
    for space in spaces:
        for e in space:
            if e.dxftype() in _DEFAULT_IGNORED_TYPES:
                continue
            candidates = _explode_insert(e) if explode_blocks and e.dxftype() == "INSERT" else (e,)
            for c in candidates:
                if not c.dxf.hasattr("layer"):
                    continue
                layer = c.dxf.layer.upper()
                if layers_set is not None and layer not in layers_set:
                    continue
                if ignore_set is not None and layer in ignore_set:
                    continue
                if types_set is not None and c.dxftype() not in types_set:
                    continue
                if ignore_types_set is not None and c.dxftype() in ignore_types_set:
                    continue
                entities.append(c)
    return entities


def _drawing_diagonal(entities) -> Optional[float]:
    """Bounding-box diagonal of a set of entities, used to derive an
    automatic, scale-aware default for max_move_distance."""
    try:
        box = bbox.extents(entities, fast=True)
    except Exception:
        return None
    if box.has_data:
        return math.dist(tuple(box.extmin), tuple(box.extmax))
    return None


def _generate_candidates(old_centers, new_centers, max_move_distance):
    """Build (distance, old_index, new_index) candidates for every
    old/new pair within max_move_distance, without materializing the
    full old x new cross product first.

    A naive nested loop over every (old, new) pair is O(n*m) in both
    time and memory - for a single dense/repetitive (type, layer) group
    (a bolt-hole grid, a rebar pattern, ...) with a few thousand
    leftover entities on each side, that alone can allocate gigabytes
    before matching even starts. Since a finite max_move_distance means
    only *spatially nearby* pairs are ever eligible, a KD-tree radius
    query finds them directly - cost scales with how many pairs are
    actually within range, not with group_size^2.

    Falls back to the full O(n*m) enumeration only when there is no
    finite cutoff at all (max_move_distance is None or infinite): in
    that case every pair is a legitimate candidate by definition, and
    no spatial index can avoid examining all of them - this is an
    explicit opt-out of the distance cutoff, not the default path.
    """
    if max_move_distance is None or not math.isfinite(max_move_distance):
        return [
            (math.dist(oc, nc), oi, ni)
            for oi, oc in enumerate(old_centers)
            for ni, nc in enumerate(new_centers)
        ]

    new_tree = cKDTree(new_centers)
    candidates = []
    for oi, oc in enumerate(old_centers):
        for ni in new_tree.query_ball_point(oc, max_move_distance):
            candidates.append((math.dist(oc, new_centers[ni]), oi, ni))
    return candidates


def _greedy_pair_candidates(candidates):
    """Claim (oi, ni) pairs from cheapest candidate up, skipping any pair
    touching an already-claimed index. `candidates` is a list of
    (distance, oi, ni) tuples, already filtered to eligible pairs;
    oi/ni are indices local to whatever old/new list the caller is
    matching within (a whole group, or a single oversized component)."""
    pairs = []
    used_o, used_n = set(), set()
    for _d, oi, ni in sorted(candidates, key=lambda c: c[0]):
        if oi in used_o or ni in used_n:
            continue
        used_o.add(oi)
        used_n.add(ni)
        pairs.append((oi, ni))
    return pairs


def _solve_hungarian_component(comp_old, comp_new, comp_edges):
    """Exact min-cost matching within one connected component of the
    eligibility graph. comp_old/comp_new are lists of group-local
    indices belonging to this component; comp_edges is the subset of
    (distance, oi, ni) candidates whose oi/ni both fall in this
    component. Returns a list of (oi, ni) pairs (group-local indices)."""
    old_pos = {oi: a for a, oi in enumerate(comp_old)}
    new_pos = {ni: b for b, ni in enumerate(comp_new)}
    n, m = len(comp_old), len(comp_new)

    real_costs = [d for d, _oi, _ni in comp_edges]
    placeholder = max(max(real_costs, default=1.0), 1.0) * _PLACEHOLDER_MULTIPLIER

    cost = np.full((n, m), placeholder, dtype=float)
    for d, oi, ni in comp_edges:
        cost[old_pos[oi], new_pos[ni]] = d

    row_idx, col_idx = linear_sum_assignment(cost)
    pairs = []
    for a, b in zip(row_idx, col_idx):
        if cost[a, b] < placeholder:
            pairs.append((comp_old[a], comp_new[b]))
    return pairs


def _match_group_optimal(n, m, candidates, optimal_match_limit, group_key, oversized_groups):
    """Optimal (min-cost) pairing within one (type, layer) group.

    Splits the group's eligibility graph (old leftovers on one side, new
    on the other, an edge wherever a candidate pair passed the
    max_move_distance gate) into connected components first - this is
    lossless, since no edge ever crosses two components by definition,
    so solving each component separately is exactly equivalent to
    solving the whole group at once. Components at or below
    optimal_match_limit are solved exactly (Hungarian/scipy); an
    oversized component falls back to greedy matching *within that
    component only*, and is reported via oversized_groups so the
    fallback is visible rather than silently degrading the result.
    """
    # union-find over n+m nodes: old index i -> node i, new index j -> node n+j
    parent = list(range(n + m))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for _d, oi, ni in candidates:
        union(oi, n + ni)

    comp_old = defaultdict(list)
    comp_new = defaultdict(list)
    for oi in range(n):
        comp_old[find(oi)].append(oi)
    for ni in range(m):
        comp_new[find(n + ni)].append(ni)

    comp_edges = defaultdict(list)
    for d, oi, ni in candidates:
        comp_edges[find(oi)].append((d, oi, ni))

    pairs = []
    for root in set(comp_old) | set(comp_new):
        olds = comp_old.get(root, [])
        news = comp_new.get(root, [])
        if not olds or not news:
            continue  # isolated leftover(s), no eligible edge -> stays removed/added

        comp_size = max(len(olds), len(news))
        edges = comp_edges.get(root, [])
        if comp_size <= optimal_match_limit:
            pairs.extend(_solve_hungarian_component(olds, news, edges))
        else:
            dxftype, layer = group_key
            oversized_groups.append((dxftype, layer, comp_size))
            pairs.extend(_greedy_pair_candidates(edges))

    return pairs


def _match_modified(
    remaining_old,
    remaining_new,
    max_move_distance: Optional[float],
    matching: str = "optimal",
    optimal_match_limit: int = DEFAULT_OPTIMAL_MATCH_LIMIT,
):
    """Pair leftover entities of the same type+layer as 'modified';
    unpaired entities are removed/added.

    matching="optimal" (default) finds the globally minimum-cost pairing
    per group via the Hungarian algorithm (falling back to greedy only
    for a component that exceeds optimal_match_limit, see
    _match_group_optimal). matching="greedy" reproduces the original
    behavior: candidates sorted by distance ascending, claimed
    cheapest-first. matching="none" skips pairing entirely - every
    leftover is reported as removed/added, nothing is ever "modified".
    This is the cheapest option by far: no per-group candidate
    generation, no distance computation, no solving at all.
    """
    if matching == "none":
        return [], list(remaining_old), list(remaining_new), [], []

    groups_old = defaultdict(list)
    for e in remaining_old:
        groups_old[(e.dxftype(), e.dxf.layer)].append(e)

    groups_new = defaultdict(list)
    for e in remaining_new:
        groups_new[(e.dxftype(), e.dxf.layer)].append(e)

    modified = []
    removed = []
    added = []
    oversized_groups = []
    unbounded_groups = []
    is_unbounded_cutoff = max_move_distance is None or not math.isfinite(max_move_distance)

    for key in set(groups_old) | set(groups_new):
        olds = groups_old.get(key, [])
        news = groups_new.get(key, [])

        if olds and news:
            if is_unbounded_cutoff and len(olds) * len(news) > UNBOUNDED_GROUP_WARN_THRESHOLD:
                dxftype, layer = key
                unbounded_groups.append((dxftype, layer, len(olds), len(news)))

            old_centers = [entity_center(e) for e in olds]
            new_centers = [entity_center(e) for e in news]

            candidates = _generate_candidates(old_centers, new_centers, max_move_distance)

            if matching == "optimal":
                pairs = _match_group_optimal(
                    len(olds), len(news), candidates, optimal_match_limit, key, oversized_groups
                )
            else:
                pairs = _greedy_pair_candidates(candidates)

            used_o = {oi for oi, _ni in pairs}
            used_n = {ni for _oi, ni in pairs}
            for oi, ni in pairs:
                modified.append((olds[oi], news[ni]))

            removed.extend(olds[i] for i in range(len(olds)) if i not in used_o)
            added.extend(news[i] for i in range(len(news)) if i not in used_n)
        else:
            removed.extend(olds)
            added.extend(news)

    return modified, removed, added, oversized_groups, unbounded_groups


def diff_entities(
    old_entities: list,
    new_entities: list,
    precision: int = 4,
    max_move_distance: Optional[float] = None,
    matching: str = "optimal",
    optimal_match_limit: int = DEFAULT_OPTIMAL_MATCH_LIMIT,
) -> DiffResult:
    """Compare two lists of entities and classify each one as
    unchanged, removed, added or modified.

    max_move_distance caps how far apart two leftover entities may be
    to still be paired up as a single "modified" entity rather than a
    separate removal + addition. If left as None (the default), it is
    derived automatically as AUTO_MATCH_RATIO of the combined drawing's
    bounding-box diagonal. Pass math.inf to disable the cap entirely -
    doing so on a large group disables the KD-tree candidate-generation
    shortcut too (see DiffResult.unbounded_groups), so it isn't free.

    matching selects how leftover entities within a (type, layer) group
    are paired up as "modified": "optimal" (default) finds the globally
    minimum-cost pairing (Hungarian algorithm); "greedy" reproduces the
    original cheapest-edge-first heuristic; "none" skips pairing
    entirely - every leftover is reported as removed/added and nothing
    is ever "modified", which is much cheaper if that distinction isn't
    needed (no candidate generation, no distance computation, no
    solving; max_move_distance is also never resolved/used).
    optimal_match_limit caps how large a single connected component of
    candidate pairs may be before falling back to greedy for just that
    component (see DiffResult.oversized_groups).
    """
    old_by_sig = defaultdict(list)
    for e in old_entities:
        old_by_sig[entity_signature(e, precision)].append(e)

    new_by_sig = defaultdict(list)
    for e in new_entities:
        new_by_sig[entity_signature(e, precision)].append(e)

    unchanged = []
    remaining_old = []
    remaining_new = []

    for sig in set(old_by_sig) | set(new_by_sig):
        olds = old_by_sig.get(sig, [])
        news = new_by_sig.get(sig, [])
        n = min(len(olds), len(news))
        for i in range(n):
            unchanged.append((olds[i], news[i]))
        remaining_old.extend(olds[n:])
        remaining_new.extend(news[n:])

    if matching != "none" and max_move_distance is None:
        diag = _drawing_diagonal(list(old_entities) + list(new_entities))
        if diag:
            max_move_distance = diag * AUTO_MATCH_RATIO

    modified, removed, added, oversized_groups, unbounded_groups = _match_modified(
        remaining_old, remaining_new, max_move_distance, matching, optimal_match_limit
    )

    return DiffResult(
        unchanged=unchanged,
        removed=removed,
        added=added,
        modified=modified,
        oversized_groups=oversized_groups,
        unbounded_groups=unbounded_groups,
    )


def diff_documents(
    old_doc: Drawing,
    new_doc: Drawing,
    precision: int = 4,
    max_move_distance: Optional[float] = None,
    layers: Optional[Iterable[str]] = None,
    ignore_layers: Optional[Iterable[str]] = None,
    entity_types: Optional[Iterable[str]] = None,
    include_paperspace: bool = False,
    explode_blocks: bool = False,
    matching: str = "optimal",
    optimal_match_limit: int = DEFAULT_OPTIMAL_MATCH_LIMIT,
    ignore_entity_types: Optional[Iterable[str]] = None,
) -> DiffResult:
    """Convenience wrapper: extract entities from both documents and diff them."""
    old_entities = extract_entities(
        old_doc,
        layers,
        ignore_layers,
        entity_types,
        include_paperspace,
        explode_blocks,
        ignore_entity_types,
    )
    new_entities = extract_entities(
        new_doc,
        layers,
        ignore_layers,
        entity_types,
        include_paperspace,
        explode_blocks,
        ignore_entity_types,
    )
    return diff_entities(
        old_entities, new_entities, precision, max_move_distance, matching, optimal_match_limit
    )


def describe_entity(entity: DXFEntity) -> str:
    """Short, human-readable one-line description of an entity, used
    in text reports and the GUI details list."""
    dxftype = entity.dxftype()
    layer = entity.dxf.layer
    try:
        if dxftype == "LINE":
            s, e = entity.dxf.start, entity.dxf.end
            detail = f"({s.x:.3g},{s.y:.3g}) -> ({e.x:.3g},{e.y:.3g})"
        elif dxftype == "CIRCLE":
            c = entity.dxf.center
            detail = f"center=({c.x:.3g},{c.y:.3g}) r={entity.dxf.radius:.3g}"
        elif dxftype == "ARC":
            c = entity.dxf.center
            detail = (
                f"center=({c.x:.3g},{c.y:.3g}) r={entity.dxf.radius:.3g} "
                f"{entity.dxf.start_angle:.1f}-{entity.dxf.end_angle:.1f} deg"
            )
        elif dxftype == "TEXT":
            detail = f'"{entity.dxf.text}"'
        elif dxftype == "MTEXT":
            text = entity.plain_text().replace("\n", " / ")
            detail = f'"{text}"'
        elif dxftype == "INSERT":
            i = entity.dxf.insert
            detail = f"block={entity.dxf.name} at ({i.x:.3g},{i.y:.3g})"
        elif dxftype in ("LWPOLYLINE", "POLYLINE"):
            n = entity.__len__() if hasattr(entity, "__len__") else "?"
            detail = f"{n} vertices"
        else:
            detail = ""
    except Exception:
        detail = ""
    return f"{dxftype} [{layer}] {detail}".strip()


def modification_summary(old_entity: DXFEntity, new_entity: DXFEntity) -> str:
    """Describe what specifically changed between a paired old/new entity."""
    old_desc = describe_entity(old_entity)
    new_desc = describe_entity(new_entity)
    return f"{old_desc}  =>  {new_desc}"
