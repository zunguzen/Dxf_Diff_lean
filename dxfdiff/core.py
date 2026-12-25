"""Entity extraction, signature computation and diffing for DXF drawings.

The overall approach mirrors a text/word diff, but operates on an
unordered collection of geometric entities instead of lines of text:

1. Every entity is reduced to a rounded, hashable "signature" that
   captures its geometry, text content and layer, but ignores
   volatile bookkeeping fields such as DXF handles.
2. Entities with an identical signature present in both drawings are
   considered *unchanged* (multiset matching, so duplicates are
   handled correctly).
3. Anything left without a signature match on the other side is
   *removed* (only in the old drawing) or *added* (only in the new
   drawing); a moved or re-texted entity shows up as a separate
   removal + addition, not as a single "modified" entity.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Optional

import ezdxf
from ezdxf import bbox
from ezdxf.document import Drawing
from ezdxf.entities import DXFEntity

# Entity types we know how to build a precise geometric signature for.
# Anything else falls back to a bounding-box based signature.
_DEFAULT_IGNORED_TYPES = {"VIEWPORT", "ACAD_TABLE"}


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


def entity_signature(entity: DXFEntity, ndigits: int = 4, layer_map=None):
    """Build a hashable, order-independent signature describing an
    entity's geometry, ignoring handles and other bookkeeping data.

    layer_map: optional Callable[[str], str] applied to the entity's
    layer for the comparison key only - the entity (and the document)
    is never modified. Renamed layers then compare as unchanged."""
    dxftype = entity.dxftype()
    layer = entity.dxf.layer
    if layer_map is not None:
        layer = layer_map(layer)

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



@dataclass
class DiffResult:
    unchanged: list = field(default_factory=list)  # list[(old, new)]
    removed: list = field(default_factory=list)  # list[old]
    added: list = field(default_factory=list)  # list[new]

    def counts(self) -> dict:
        return {
            "unchanged": len(self.unchanged),
            "removed": len(self.removed),
            "added": len(self.added),
        }

    def totals(self) -> dict:
        """Total compared-entity count on each side (unchanged + that
        side's own removed/added). Useful to sanity-check a load: e.g.
        if `new` is a tiny fraction of `old`, the new file likely
        failed to convert/load fully (missing xrefs, entities left in
        a different layout, DWG conversion truncation, ...) rather
        than the drawing actually losing that much content."""
        unchanged = len(self.unchanged)
        return {
            "old": unchanged + len(self.removed),
            "new": unchanged + len(self.added),
        }

    @property
    def is_identical(self) -> bool:
        return not (self.removed or self.added)

    def lopsided_warning(self, ratio_threshold: float = 0.1):
        """Flag a suspicious old/new entity-count imbalance that more
        likely indicates one file failed to load fully (missing xrefs,
        content sitting in a different layout, a partial/failed DWG
        conversion, ...) than an actual massive drawing change.

        Returns (kind, kwargs) for report.py to render as English
        text - kind is "zero" (one side has no comparable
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
    single atomic entity - block references only match as "unchanged"
    if the referenced block, insertion point, rotation and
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


def diff_entities(
    old_entities: list,
    new_entities: list,
    precision: int = 4,
    layer_map=None,
) -> DiffResult:
    """Compare two lists of entities and classify each one as
    unchanged, removed or added.

    Entities with an identical signature (type, layer, geometry, text
    content - rounded to `precision` decimal places) in both lists are
    unchanged. Everything without a signature match on the other side
    is removed (old only) or added (new only); no move/edit pairing is
    attempted, so a moved or re-texted entity always shows up as a
    separate removal + addition.

    layer_map: optional Callable[[str], str] applied to the layer when
    building signatures - vocabulary drift (renamed layers) compares as
    unchanged; entities keep their original layers.
    """
    old_by_sig = defaultdict(list)
    for e in old_entities:
        old_by_sig[entity_signature(e, precision, layer_map)].append(e)

    new_by_sig = defaultdict(list)
    for e in new_entities:
        new_by_sig[entity_signature(e, precision, layer_map)].append(e)

    unchanged = []
    removed = []
    added = []

    for sig in set(old_by_sig) | set(new_by_sig):
        olds = old_by_sig.get(sig, [])
        news = new_by_sig.get(sig, [])
        n = min(len(olds), len(news))
        for i in range(n):
            unchanged.append((olds[i], news[i]))
        removed.extend(olds[n:])
        added.extend(news[n:])

    return DiffResult(unchanged=unchanged, removed=removed, added=added)


def diff_documents(
    old_doc: Drawing,
    new_doc: Drawing,
    precision: int = 4,
    layers: Optional[Iterable[str]] = None,
    ignore_layers: Optional[Iterable[str]] = None,
    entity_types: Optional[Iterable[str]] = None,
    include_paperspace: bool = False,
    explode_blocks: bool = False,
    ignore_entity_types: Optional[Iterable[str]] = None,
    layer_map=None,
) -> DiffResult:
    """Convenience wrapper: extract entities from both documents and diff them.

    layer_map: optional Callable[[str], str] applied to the layer in the
    comparison signature - documents are not modified; renamed layers
    compare as unchanged. Filters (layers/ignore_layers/entity_types)
    keep operating on the original layers."""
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
    return diff_entities(old_entities, new_entities, precision, layer_map)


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


