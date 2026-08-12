"""Build a color-coded diff DXF document from a DiffResult, and render
it (or any DXF layout) to a raster/vector image."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import ezdxf
from ezdxf import bbox
from ezdxf.addons.importer import Importer
from ezdxf.document import Drawing

from .core import DiffResult

# AutoCAD Color Index per diff status. Chosen to read like a classic
# text diff: red = removed, green = added, orange/cyan pair = modified
# (old vs. new), dim gray = unchanged context.
STATUS_STYLE = {
    "unchanged": {"layer": "DIFF_UNCHANGED", "color": 9, "linetype": "CONTINUOUS"},
    "removed": {"layer": "DIFF_REMOVED", "color": 1, "linetype": "DASHED"},
    "added": {"layer": "DIFF_ADDED", "color": 3, "linetype": "CONTINUOUS"},
    "modified_old": {"layer": "DIFF_MODIFIED_OLD", "color": 30, "linetype": "DASHED"},
    "modified_new": {"layer": "DIFF_MODIFIED_NEW", "color": 4, "linetype": "CONTINUOUS"},
}

LEGEND = [
    ("Unchanged", STATUS_STYLE["unchanged"]["color"]),
    ("Removed (old only)", STATUS_STYLE["removed"]["color"]),
    ("Added (new only)", STATUS_STYLE["added"]["color"]),
    ("Modified - old", STATUS_STYLE["modified_old"]["color"]),
    ("Modified - new", STATUS_STYLE["modified_new"]["color"]),
]


def _ensure_layers(doc: Drawing, statuses) -> None:
    """Create (or restyle) only the DIFF_* layers actually needed for
    this diff - a status with no entities at all (e.g. no "removed" in
    this comparison) gets no layer, instead of every export always
    carrying all 5 layers regardless of whether anything uses them."""
    for status in statuses:
        style = STATUS_STYLE[status]
        if style["layer"] in doc.layers:
            # Force the expected color/linetype even if the layer already
            # existed (relevant in overlay mode, where `doc` starts as a
            # clone of the new file and could coincidentally already have
            # a same-named layer).
            layer = doc.layers.get(style["layer"])
            layer.color = style["color"]
            layer.dxf.linetype = style["linetype"]
        else:
            doc.layers.add(name=style["layer"], color=style["color"], linetype=style["linetype"])


# Layers no export should ever prune, regardless of use - "0" is a
# mandatory DXF table entry, "Defpoints" is a de-facto standard
# dimension-definition-points layer that ezdxf/AutoCAD create by
# convention and that CAD users expect to keep seeing even when empty.
_RESERVED_LAYERS = {"0", "DEFPOINTS"}


def _referenced_layers(doc: Drawing) -> set:
    """Every layer name actually referenced by an entity anywhere in
    the document - modelspace, paperspace and every block definition
    (`doc.blocks` already covers all of these, since layouts are
    themselves implemented as blocks internally)."""
    names = set()
    for block in doc.blocks:
        for e in block:
            if e.dxf.hasattr("layer"):
                names.add(e.dxf.layer)
    return names


def _prune_leaked_layers(doc: Drawing, protected: set) -> None:
    """Remove layers that exist only as an unwanted side effect of
    cross-document import, not because anything actually needs them.

    `Importer.import_entity()` (see _import_and_style) copies whatever
    resources an entity depends on - including its *original* layer -
    before that entity gets reassigned onto a DIFF_* layer a moment
    later. The old entity's original layer (e.g. a "removed" line's
    "WALLS" from the *old* file) then sits in the target document's
    layer table, unused by anything, polluting the export with layers
    that never belonged there. `protected` is the set of layers that
    legitimately predate this build (in overlay mode: whatever new_doc
    already had, kept even if unused, since "preserve as-is" - see
    build_diff_document); nothing needs protecting in default mode,
    since every entity there always ends up on a DIFF_* layer."""
    used = _referenced_layers(doc)
    for layer in list(doc.layers):
        name = layer.dxf.name
        if name.upper() in _RESERVED_LAYERS or name in protected or name in used:
            continue
        doc.layers.remove(name)


def _clone_document(doc: Drawing) -> Drawing:
    """Full-fidelity, independent copy of a document - every layer,
    block, style and entity - via an in-memory DXF round-trip, so the
    original document is never mutated."""
    import io

    buffer = io.StringIO()
    doc.write(buffer)
    buffer.seek(0)
    return ezdxf.read(buffer)


def _new_target_document(dxfversion: str) -> Drawing:
    """Fresh document for the default (non-overlay) export: just the
    linetypes our own DIFF_* layers need (e.g. DASHED), without pulling
    in ezdxf's bundled extra text styles (setup=True's OpenSans/
    Liberation font styles etc.) that the source files never asked for.
    """
    from ezdxf.tools import standards

    target = ezdxf.new(dxfversion)
    standards.setup_linetypes(target)
    return target


def _sync_standard_style_from_new(target: Drawing, new_doc: Drawing) -> None:
    """Force target's "Standard" text style and dimension style to
    match new_doc's actual definitions.

    Both table names always exist in any document (required by the DXF
    spec, and ezdxf's own Importer.finalize() depends on "Standard"
    text style existing internally) - so a bare ezdxf.new() target's
    generic placeholder would otherwise silently survive even when the
    source files define a real customized "Standard" (a very common
    case: many drawings use "Standard" as their only, customized text
    style), since Importer.finalize() only imports a table entry that
    doesn't already exist by name.

    TrueType fonts (e.g. "PT Sans Narrow") are a separate case: DXF
    leaves the plain font *filename* field (dxf.font) blank for them
    and stores the actual family name/bold/italic flags as "extended
    font data" instead, which isn't a regular DXF attribute and so
    needs its own copy step - otherwise the style comes through with
    a blank font name and falls back to some default font.
    """
    for table_name in ("styles", "dimstyles"):
        target_table = getattr(target, table_name)
        source_table = getattr(new_doc, table_name)
        if "Standard" not in target_table or "Standard" not in source_table:
            continue
        target_entry = target_table.get("Standard")
        source_entry = source_table.get("Standard")
        for name, value in source_entry.dxf.all_existing_dxf_attribs().items():
            if name in ("handle", "owner", "name"):
                continue
            try:
                target_entry.dxf.set(name, value)
            except Exception:
                pass
        if table_name == "styles" and source_entry.has_extended_font_data:
            family, italic, bold = source_entry.get_extended_font_data()
            target_entry.set_extended_font_data(family, italic=italic, bold=bold)


def _fit_view_to_content(doc: Drawing) -> None:
    """Point the saved view at the document's actual content and make
    sure modelspace (where all diffed geometry lives) is what's shown
    when the file is opened.

    Without this, a freshly built document's header extents ($EXTMIN/
    $EXTMAX) are left at ezdxf's empty-drawing sentinel values, and in
    overlay mode the cloned document may inherit the source file's
    last-saved view/active tab (which, in the common case of a drawing
    last left open on a paperspace/layout sheet, wouldn't be looking at
    modelspace at all) - either way some viewers would open the file
    zoomed to nowhere or on the wrong tab, looking empty even though
    the geometry is there.
    """
    box = bbox.extents(doc.modelspace(), fast=True)
    if not box.has_data:
        return

    doc.header["$EXTMIN"] = tuple(box.extmin)
    doc.header["$EXTMAX"] = tuple(box.extmax)
    doc.header["$TILEMODE"] = 1  # show modelspace, not a leftover paperspace layout tab

    center = box.center
    width, height = box.size.x, box.size.y
    margin = 1.1  # a little breathing room around the content, like a real "zoom extents"
    for vport in doc.viewports.get_config("*Active"):
        vport.dxf.center = (center.x, center.y)
        vport.dxf.height = max(height, 1e-6) * margin
        vport.dxf.aspect_ratio = (width / height) if height > 1e-9 else 1.0


def _import_and_style(importer: Importer, entity, target_layout, status: str):
    style = STATUS_STYLE[status]
    idx = len(target_layout)
    importer.import_entity(entity, target_layout)
    if len(target_layout) <= idx:
        return None  # entity type not supported by the importer, silently skipped
    new_entity = target_layout[idx]
    new_entity.dxf.layer = style["layer"]
    new_entity.dxf.color = style["color"]
    new_entity.dxf.linetype = style["linetype"]
    for attr in ("true_color", "transparency"):
        if new_entity.dxf.hasattr(attr):
            new_entity.dxf.discard(attr)
    return new_entity


def _duplicate_within(target: Drawing, entity, target_layout, status: str):
    """Copy an entity that already lives in `target` onto its DIFF_*
    highlight layer, entirely within the same document (no Importer
    involved) - see _add_new_doc_entity for why this matters.

    Uses ezdxf.entities.factory.bind() rather than a bare
    target.entitydb.add() to register the copy: bind() is what invokes
    an entity's post_bind_hook(), which some entity types rely on to
    finish construction after being attached to a document - most
    notably DIMENSION, whose .copy() deliberately clears its rendered
    geometry block reference (two dimensions must not share one cached
    render) and expects post_bind_hook() to build a fresh one. Calling
    entitydb.add() directly - as this used to do - assigns the new
    entity a handle before target_layout.add_entity() runs, which
    makes add_entity() skip its own bind() call (it only binds
    entities that don't already have a handle), silently skipping
    post_bind_hook() too and leaving e.g. a DIMENSION with no geometry
    at all - invisible, and exactly the kind of malformed entity a
    strict reader like AutoCAD flags for an automatic repair pass.
    """
    from ezdxf.entities import factory

    style = STATUS_STYLE[status]
    new_entity = entity.copy()
    factory.bind(new_entity, target)
    target_layout.add_entity(new_entity)
    new_entity.dxf.layer = style["layer"]
    new_entity.dxf.color = style["color"]
    new_entity.dxf.linetype = style["linetype"]
    for attr in ("true_color", "transparency"):
        if new_entity.dxf.hasattr(attr):
            new_entity.dxf.discard(attr)
    return new_entity


def _add_new_doc_entity(
    target: Drawing, importer_new: Importer, entity, target_layout, status: str, overlay: bool
):
    """Place a new_doc-sourced entity (added/modified_new) onto its
    DIFF_* layer.

    In overlay mode, `target` already started as a full clone of
    new_doc, so it already contains this exact entity natively (same
    handle, since the clone round-trip preserves handles) - duplicate
    that existing copy within target itself instead of cross-document
    importing it again from new_doc. Re-importing would make the
    Importer think e.g. a referenced block is a *new*, unrelated one
    (it only checks for a name collision, not "is this the same
    document's own content"), silently spawning a renamed duplicate
    block (e.g. "CHAIR" -> "CHAIR0") for every such entity - harmless
    to ezdxf's own validation but the kind of redundant/inconsistent
    structure that makes stricter viewers (e.g. AutoCAD) flag the file
    for an automatic audit/recovery on open.
    """
    if overlay:
        native = target.entitydb.get(entity.dxf.handle)
        if native is not None:
            return _duplicate_within(target, native, target_layout, status)
    return _import_and_style(importer_new, entity, target_layout, status)


def build_diff_document(
    diff_result: DiffResult,
    old_doc: Drawing,
    new_doc: Drawing,
    include_unchanged: bool = True,
    dxfversion: Optional[str] = None,
    overlay: bool = False,
) -> Drawing:
    """Build the diff DXF document.

    Default (overlay=False): a fresh, minimal document containing only
    the classified entities, recolored and re-layered by diff status.

    overlay=True: start from a full, independent copy of `new_doc` -
    every layer, block, style and entity it has is preserved as-is -
    and only *add* to it: removed/modified_old entities (which don't
    exist in the new file at all) are imported from `old_doc` onto
    their DIFF_* layers, and added/modified_new entities get an
    additional highlighted copy on their DIFF_* layer alongside the
    original already sitting on its native layer. Unchanged entities
    need no extra copy - they're already present natively. The result:
    turning off the DIFF_* layers in a CAD viewer shows exactly the new
    file, unchanged; turning them on overlays the diff on top of it.
    `include_unchanged` and `dxfversion` are ignored in this mode (the
    new file's own version/content already includes everything
    unchanged).
    """
    if overlay:
        target = _clone_document(new_doc)
        # Layers new_doc already had, before any cross-document import -
        # "preserve as-is" (see docstring) applies to these even if
        # unused, but anything that shows up afterward is scrutinized
        # (see _prune_leaked_layers below).
        protected_layers = {layer.dxf.name for layer in target.layers}
    else:
        version = dxfversion or new_doc.dxfversion
        target = _new_target_document(version)
        protected_layers = set()

    used_statuses = set()
    if include_unchanged and not overlay and diff_result.unchanged:
        used_statuses.add("unchanged")
    if diff_result.removed:
        used_statuses.add("removed")
    if diff_result.added:
        used_statuses.add("added")
    if diff_result.modified:
        used_statuses.add("modified_old")
        used_statuses.add("modified_new")

    _ensure_layers(target, used_statuses)
    msp = target.modelspace()

    importer_old = Importer(old_doc, target)
    importer_new = Importer(new_doc, target)

    if include_unchanged and not overlay:
        for _old_e, new_e in diff_result.unchanged:
            _import_and_style(importer_new, new_e, msp, "unchanged")

    for e in diff_result.removed:
        _import_and_style(importer_old, e, msp, "removed")

    for e in diff_result.added:
        _add_new_doc_entity(target, importer_new, e, msp, "added", overlay)

    for old_e, new_e in diff_result.modified:
        _import_and_style(importer_old, old_e, msp, "modified_old")
        _add_new_doc_entity(target, importer_new, new_e, msp, "modified_new", overlay)

    importer_old.finalize()
    importer_new.finalize()
    if not overlay:
        _sync_standard_style_from_new(target, new_doc)
    _prune_leaked_layers(target, protected_layers)
    _fit_view_to_content(target)
    # Final safety net: repair anything ezdxf's own structural audit can
    # fix (handle/owner inconsistencies, missing table entries, ...) and
    # remember anything it couldn't, so a caller can warn the user - a
    # stricter reader (e.g. AutoCAD) flagging the file for an automatic
    # repair pass on open is a strong signal something here needs it.
    target.dxfdiff_audit_errors = audit_and_repair(target)
    return target


def audit_and_repair(doc: Drawing) -> list:
    """Run ezdxf's structural audit on `doc`, fixing anything it can
    fix in place, and return human-readable descriptions of any
    remaining (unfixable) problems."""
    auditor = doc.audit()
    return [err.message for err in auditor.errors]


def hide_layers(doc: Drawing, hidden_statuses) -> None:
    """Turn off (not delete) the DIFF_* layers for the given statuses,
    in place. Entities stay in the file exactly as built - only the
    layer's visibility flag changes, so any CAD viewer opens with them
    hidden by default but can toggle them back on. A status whose
    layer doesn't exist in this doc (e.g. an empty category - see
    _ensure_layers) is silently skipped."""
    for status in hidden_statuses:
        style = STATUS_STYLE.get(status)
        if style is None or style["layer"] not in doc.layers:
            continue
        doc.layers.get(style["layer"]).off()


def with_hidden_layers(doc: Drawing, hidden_statuses) -> Drawing:
    """Independent copy of `doc` with the given DIFF_* layers turned
    off - the original `doc` is left untouched, so it's still safe to
    render images or export again from it afterward without the
    layers being unexpectedly hidden there too."""
    if not hidden_statuses:
        return doc
    target = _clone_document(doc)
    hide_layers(target, hidden_statuses)
    return target


def status_layer_filter(hidden_statuses):
    """Build a filter_func (for Frontend.draw_layout / qsave) that hides
    entities belonging to the given diff statuses, identified by the
    DIFF_* layer they were placed on. `hidden_statuses` is an iterable
    of keys from STATUS_STYLE, e.g. {"unchanged", "modified_old"}."""
    hidden_layers = {STATUS_STYLE[s]["layer"] for s in hidden_statuses if s in STATUS_STYLE}
    if not hidden_layers:
        return None
    return lambda entity: entity.dxf.layer not in hidden_layers


def render_to_file(
    doc: Drawing, path, dpi: int = 200, bg: str = "#FFFFFF", filter_func=None
) -> None:
    """Render a document's modelspace to PNG/SVG/PDF (format is taken
    from the file extension)."""
    from ezdxf.addons.drawing.matplotlib import qsave

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    qsave(doc.modelspace(), str(path), dpi=dpi, bg=bg, filter_func=filter_func)


def render_to_axes(doc: Drawing, ax, bg: str = "#FFFFFF", filter_func=None) -> None:
    """Render a document's modelspace onto an existing matplotlib Axes,
    used by the GUI to embed the diff view in a canvas."""
    from ezdxf.addons.drawing import RenderContext, Frontend
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    from ezdxf.addons.drawing.properties import LayoutProperties

    ctx = RenderContext(doc)
    layout_properties = LayoutProperties.from_layout(doc.modelspace())
    if bg is not None:
        layout_properties.set_colors(bg)
    # adjust_figure=False: keep the embedding Figure at its own size
    # (fills the Tk canvas widget) instead of shrinking it to match the
    # drawing's aspect ratio, which would leave the render pinned small
    # in a corner of the widget.
    backend = MatplotlibBackend(ax, adjust_figure=False)
    Frontend(ctx, backend).draw_layout(
        doc.modelspace(),
        finalize=True,
        layout_properties=layout_properties,
        filter_func=filter_func,
    )
