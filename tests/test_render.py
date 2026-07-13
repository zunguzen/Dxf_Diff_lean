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
