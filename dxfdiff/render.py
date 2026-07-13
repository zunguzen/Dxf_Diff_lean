"""Build a color-coded diff DXF document from a DiffResult, and render
it (or any DXF layout) to a raster/vector image."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import ezdxf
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


def _ensure_layers(doc: Drawing) -> None:
    for style in STATUS_STYLE.values():
        if style["layer"] not in doc.layers:
            doc.layers.add(name=style["layer"], color=style["color"], linetype=style["linetype"])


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


def build_diff_document(
    diff_result: DiffResult,
    old_doc: Drawing,
    new_doc: Drawing,
    include_unchanged: bool = True,
    dxfversion: Optional[str] = None,
) -> Drawing:
    """Copy every classified entity into a fresh document, recolored
    and re-layered by its diff status so it can be opened in any DXF
    viewer or rendered to an image."""
    version = dxfversion or new_doc.dxfversion
    target = ezdxf.new(version, setup=True)
    _ensure_layers(target)
    msp = target.modelspace()

    importer_old = Importer(old_doc, target)
    importer_new = Importer(new_doc, target)

    if include_unchanged:
        for _old_e, new_e in diff_result.unchanged:
            _import_and_style(importer_new, new_e, msp, "unchanged")

    for e in diff_result.removed:
        _import_and_style(importer_old, e, msp, "removed")

    for e in diff_result.added:
        _import_and_style(importer_new, e, msp, "added")

    for old_e, new_e in diff_result.modified:
        _import_and_style(importer_old, old_e, msp, "modified_old")
        _import_and_style(importer_new, new_e, msp, "modified_new")

    importer_old.finalize()
    importer_new.finalize()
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
