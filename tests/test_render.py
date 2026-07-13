import ezdxf

from dxfdiff.core import diff_documents
from dxfdiff.render import build_diff_document, render_to_file, status_layer_filter


def _fixtures():
    old = ezdxf.new("R2010")
    old_msp = old.modelspace()
    old_msp.add_line((0, 0), (10, 0))
    old_msp.add_circle((5, 5), 2)

    new = ezdxf.new("R2010")
    new_msp = new.modelspace()
    new_msp.add_line((0, 0), (10, 0))
    new_msp.add_circle((5, 5), 3)
    new_msp.add_line((20, 20), (30, 30))
    return old, new


def test_build_diff_document_layers_and_colors():
    old, new = _fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new)

    layers = {layer.dxf.name for layer in target.layers}
    assert "DIFF_UNCHANGED" in layers
    assert "DIFF_ADDED" in layers
    assert "DIFF_MODIFIED_OLD" in layers
    assert "DIFF_MODIFIED_NEW" in layers

    entities_by_layer = {}
    for e in target.modelspace():
        entities_by_layer.setdefault(e.dxf.layer, []).append(e)

    assert len(entities_by_layer.get("DIFF_UNCHANGED", [])) == 1
    assert len(entities_by_layer.get("DIFF_ADDED", [])) == 1
    assert len(entities_by_layer.get("DIFF_MODIFIED_OLD", [])) == 1
    assert len(entities_by_layer.get("DIFF_MODIFIED_NEW", [])) == 1


def test_unchanged_entities_are_sourced_from_new_document():
    # Same geometry/layer (so the two lines match as "unchanged" by
    # signature) but a non-signature attribute differs, so we can tell
    # which document's copy actually landed in the diff output.
    old = ezdxf.new("R2010")
    old.modelspace().add_line((0, 0), (10, 0), dxfattribs={"thickness": 0})

    new = ezdxf.new("R2010")
    new.modelspace().add_line((0, 0), (10, 0), dxfattribs={"thickness": 99})

    result = diff_documents(old, new)
    assert result.counts()["unchanged"] == 1

    target = build_diff_document(result, old, new)
    unchanged = [e for e in target.modelspace() if e.dxf.layer == "DIFF_UNCHANGED"]
    assert len(unchanged) == 1
    assert unchanged[0].dxf.thickness == 99


def test_build_diff_document_can_omit_unchanged():
    old, new = _fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new, include_unchanged=False)

    layers = {e.dxf.layer for e in target.modelspace()}
    assert "DIFF_UNCHANGED" not in layers


def test_render_to_file_writes_png(tmp_path):
    old, new = _fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new)

    out = tmp_path / "diff.png"
    render_to_file(target, out)

    assert out.exists()
    assert out.stat().st_size > 0


def test_status_layer_filter_hides_selected_categories():
    old, new = _fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new)

    f = status_layer_filter({"unchanged"})
    visible = [e for e in target.modelspace() if f(e)]
    assert all(e.dxf.layer != "DIFF_UNCHANGED" for e in visible)

    assert status_layer_filter([]) is None


def _overlay_fixtures():
    old = ezdxf.new("R2010", setup=True)
    old.layers.add("WALLS", color=7)
    old_msp = old.modelspace()
    old_msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "WALLS"})  # unchanged
    old_msp.add_circle((5, 0), 1, dxfattribs={"layer": "WALLS"})  # removed

    new = ezdxf.new("R2010", setup=True)
    new.layers.add("WALLS", color=7)
    new.layers.add("FURNITURE", color=2)
    new_msp = new.modelspace()
    new_msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "WALLS"})  # unchanged
    new_msp.add_lwpolyline([(20, 20), (25, 20), (25, 25)], dxfattribs={"layer": "FURNITURE"})  # added
    # untouched by the diff at all - proves the whole new file is preserved
    new_msp.add_circle((50, 50), 3, dxfattribs={"layer": "FURNITURE"})
    return old, new


def test_overlay_preserves_new_documents_full_structure():
    old, new = _overlay_fixtures()
    result = diff_documents(old, new)

    target = build_diff_document(result, old, new, overlay=True)

    # every layer new.dxf had is preserved, plus the DIFF_* overlay layers
    layers = {layer.dxf.name for layer in target.layers}
    assert {"WALLS", "FURNITURE"} <= layers
    assert {"DIFF_REMOVED", "DIFF_ADDED"} <= layers

    # the entity unrelated to the diff is still there, on its native layer
    circles = [e for e in target.modelspace() if e.dxftype() == "CIRCLE" and e.dxf.layer == "FURNITURE"]
    assert len(circles) == 1
    assert circles[0].dxf.center.x == 50


def test_overlay_does_not_duplicate_unchanged_entities():
    old, new = _overlay_fixtures()
    result = diff_documents(old, new)

    target = build_diff_document(result, old, new, overlay=True)

    lines = [e for e in target.modelspace() if e.dxftype() == "LINE"]
    assert len(lines) == 1  # native copy only, no DIFF_UNCHANGED duplicate
    assert lines[0].dxf.layer == "WALLS"
    assert not any(e.dxf.layer == "DIFF_UNCHANGED" for e in target.modelspace())


def test_overlay_duplicates_added_entities_and_imports_removed():
    old, new = _overlay_fixtures()
    result = diff_documents(old, new)

    target = build_diff_document(result, old, new, overlay=True)

    # "added" exists twice: once native (FURNITURE), once highlighted (DIFF_ADDED)
    polylines = [e for e in target.modelspace() if e.dxftype() == "LWPOLYLINE"]
    assert {e.dxf.layer for e in polylines} == {"FURNITURE", "DIFF_ADDED"}

    # "removed" only exists on the DIFF_REMOVED overlay layer (it's not part of new.dxf)
    circles_walls = [e for e in target.modelspace() if e.dxftype() == "CIRCLE" and e.dxf.layer == "WALLS"]
    circles_removed = [e for e in target.modelspace() if e.dxftype() == "CIRCLE" and e.dxf.layer == "DIFF_REMOVED"]
    assert circles_walls == []
    assert len(circles_removed) == 1


def test_overlay_hiding_diff_layers_reproduces_plain_new_file():
    old, new = _overlay_fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new, overlay=True)

    f = status_layer_filter({"removed", "added", "modified_old", "modified_new", "unchanged"})
    visible = [e for e in target.modelspace() if f(e)]

    assert {(e.dxftype(), e.dxf.layer) for e in visible} == {
        ("LINE", "WALLS"),
        ("LWPOLYLINE", "FURNITURE"),
        ("CIRCLE", "FURNITURE"),
    }


def test_overlay_does_not_mutate_source_documents():
    old, new = _overlay_fixtures()
    old_entity_count = len(old.modelspace())
    new_entity_count = len(new.modelspace())
    new_layer_names = {layer.dxf.name for layer in new.layers}

    result = diff_documents(old, new)
    build_diff_document(result, old, new, overlay=True)

    assert len(old.modelspace()) == old_entity_count
    assert len(new.modelspace()) == new_entity_count
    assert {layer.dxf.name for layer in new.layers} == new_layer_names  # no DIFF_* leaked in


def test_overlay_output_is_a_valid_reloadable_dxf(tmp_path):
    old, new = _overlay_fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new, overlay=True)

    out = tmp_path / "overlay.dxf"
    target.saveas(out)

    reloaded = ezdxf.readfile(str(out))
    assert len(reloaded.modelspace()) == len(target.modelspace())
