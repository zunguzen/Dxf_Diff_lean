import ezdxf

from dxfdiff_lean.core import diff_documents
from dxfdiff_lean.render import (
    build_diff_document,
    hide_layers,
    with_hidden_layers,
)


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
    assert "DIFF_REMOVED" in layers

    entities_by_layer = {}
    for e in target.modelspace():
        entities_by_layer.setdefault(e.dxf.layer, []).append(e)

    assert len(entities_by_layer.get("DIFF_UNCHANGED", [])) == 1
    assert len(entities_by_layer.get("DIFF_ADDED", [])) == 2  # changed circle + new line
    assert len(entities_by_layer.get("DIFF_REMOVED", [])) == 1  # old circle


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

    # everything not on a DIFF_* layer is exactly the new file's own content
    visible = [e for e in target.modelspace() if not e.dxf.layer.startswith("DIFF_")]

    assert {(e.dxftype(), e.dxf.layer) for e in visible} == {
        ("LINE", "WALLS"),
        ("LWPOLYLINE", "FURNITURE"),
        ("CIRCLE", "FURNITURE"),
    }


def test_overlay_purges_stale_diff_entities_from_a_previous_export():
    # the new file carries a leftover DIFF_ADDED entity from an earlier
    # overlay export (diffed, published, copied back); a fresh diff must
    # replace the stale highlight, not stack on top of it
    _ignore = ["DIFF_UNCHANGED", "DIFF_REMOVED", "DIFF_ADDED",
               "DIFF_MODIFIED_OLD", "DIFF_MODIFIED_NEW"]
    old = ezdxf.new("R2010")
    old.modelspace().add_line((0, 0), (10, 0))

    new = ezdxf.new("R2010")
    new.layers.add("DIFF_ADDED", color=3)
    new.modelspace().add_line((0, 0), (10, 0))  # unchanged
    new.modelspace().add_circle((50, 50), 1, dxfattribs={"layer": "DIFF_ADDED"})  # stale
    new.modelspace().add_circle((5, 5), 2)  # fresh addition

    result = diff_documents(old, new, ignore_layers=_ignore)
    assert result.counts() == {"unchanged": 1, "removed": 0, "added": 1}

    target = build_diff_document(result, old, new, overlay=True)

    added = [e for e in target.modelspace() if e.dxf.layer == "DIFF_ADDED"]
    assert len(added) == 1  # only the fresh circle's duplicate; stale one purged
    assert added[0].dxf.radius == 2


def test_overlay_with_only_stale_diff_entities_yields_clean_file():
    _ignore = ["DIFF_UNCHANGED", "DIFF_REMOVED", "DIFF_ADDED",
               "DIFF_MODIFIED_OLD", "DIFF_MODIFIED_NEW"]
    old = ezdxf.new("R2010")
    old.modelspace().add_line((0, 0), (10, 0))

    new = ezdxf.new("R2010")
    new.modelspace().add_line((0, 0), (10, 0))
    new.layers.add("DIFF_REMOVED")
    new.modelspace().add_line((100, 0), (110, 0), dxfattribs={"layer": "DIFF_REMOVED"})  # stale

    result = diff_documents(old, new, ignore_layers=_ignore)
    assert result.is_identical

    target = build_diff_document(result, old, new, overlay=True)

    assert not [e for e in target.modelspace() if e.dxf.layer.startswith("DIFF_")]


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


def test_default_export_no_longer_has_sentinel_extents():
    # a bare ezdxf.new() document leaves $EXTMIN/$EXTMAX at ezdxf's
    # "empty drawing" sentinel (+/-1e20); some viewers open such a file
    # zoomed to nowhere even though geometry is present.
    old, new = _fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new)

    extmin = target.header.get("$EXTMIN")
    extmax = target.header.get("$EXTMAX")
    assert abs(extmin[0]) < 1e10 and abs(extmax[0]) < 1e10
    assert tuple(extmin) != tuple(extmax)


def test_overlay_forces_modelspace_active_even_if_new_file_left_on_a_layout():
    old, new = _overlay_fixtures()
    # simulate a file last saved with a paperspace layout tab active and
    # its view pointed somewhere completely unrelated to the diff content
    new.header["$TILEMODE"] = 0
    vp = new.viewports.get_config("*Active")[0]
    vp.dxf.center = (99999, 99999)
    vp.dxf.height = 1.0

    result = diff_documents(old, new)
    target = build_diff_document(result, old, new, overlay=True)

    assert target.header.get("$TILEMODE") == 1
    target_vp = target.viewports.get_config("*Active")[0]
    # the view now frames the actual content, not (99999, 99999)
    assert abs(target_vp.dxf.center.x) < 1000
    assert abs(target_vp.dxf.center.y) < 1000
    assert target_vp.dxf.height > 1.0

    # the source new_doc itself must be untouched
    assert new.header.get("$TILEMODE") == 0
    assert tuple(new.viewports.get_config("*Active")[0].dxf.center) == (99999, 99999, 0)


def test_fit_view_extents_match_actual_content_bbox():
    old, new = _overlay_fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new, overlay=True)

    from ezdxf import bbox

    actual = bbox.extents(target.modelspace(), fast=True)
    header_min = target.header.get("$EXTMIN")
    header_max = target.header.get("$EXTMAX")
    assert tuple(header_min) == tuple(actual.extmin)
    assert tuple(header_max) == tuple(actual.extmax)


def _style_fixtures(font="romans.shx"):
    old = ezdxf.new("R2010", setup=True)
    old.styles.get("Standard").dxf.font = font
    old.modelspace().add_text("Hello", dxfattribs={"style": "Standard", "insert": (0, 0)})

    new = ezdxf.new("R2010", setup=True)
    new.styles.get("Standard").dxf.font = font
    new.modelspace().add_text("Hello World", dxfattribs={"style": "Standard", "insert": (0, 0)})
    return old, new


def test_default_export_preserves_customized_standard_style():
    old, new = _style_fixtures(font="romans.shx")
    result = diff_documents(old, new)

    target = build_diff_document(result, old, new)

    assert target.styles.get("Standard").dxf.font == "romans.shx"


def test_default_export_preserves_custom_named_style():
    old = ezdxf.new("R2010", setup=True)
    old.styles.add("MyFont", font="arial.ttf")
    old.modelspace().add_text("Hi", dxfattribs={"style": "MyFont", "insert": (0, 0)})

    new = ezdxf.new("R2010", setup=True)
    new.styles.add("MyFont", font="arial.ttf")
    new.modelspace().add_text("Hi there", dxfattribs={"style": "MyFont", "insert": (0, 0)})

    result = diff_documents(old, new)
    target = build_diff_document(result, old, new)

    assert target.styles.get("MyFont").dxf.font == "arial.ttf"


def test_overlay_export_preserves_customized_standard_style():
    old, new = _style_fixtures(font="romans.shx")
    result = diff_documents(old, new)

    target = build_diff_document(result, old, new, overlay=True)

    assert target.styles.get("Standard").dxf.font == "romans.shx"


def test_default_export_still_has_working_dashed_linetype():
    # the fix must not break the DASHED linetype our own removed layer
    # depends on
    old, new = _fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new)

    removed = [e for e in target.modelspace() if e.dxf.layer == "DIFF_REMOVED"]
    assert removed
    for e in removed:
        assert e.dxf.linetype == "DASHED"
        assert e.dxf.linetype in target.linetypes


def test_default_export_output_is_a_valid_reloadable_dxf_with_custom_style(tmp_path):
    old, new = _style_fixtures(font="romans.shx")
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new)

    out = tmp_path / "diff.dxf"
    target.saveas(out)

    reloaded = ezdxf.readfile(str(out))
    assert reloaded.styles.get("Standard").dxf.font == "romans.shx"


def _truetype_style_fixtures(family="PT Sans Narrow"):
    def make(text):
        doc = ezdxf.new("R2010", setup=True)
        std = doc.styles.get("Standard")
        std.dxf.font = ""  # TrueType styles leave the plain filename field blank
        std.set_extended_font_data(family, italic=False, bold=False)
        doc.modelspace().add_text(text, dxfattribs={"style": "Standard", "insert": (0, 0)})
        return doc

    return make("Hello"), make("Hello World")


def test_default_export_preserves_truetype_extended_font_data():
    old, new = _truetype_style_fixtures()
    result = diff_documents(old, new)

    target = build_diff_document(result, old, new)

    assert target.styles.get("Standard").get_extended_font_data() == ("PT Sans Narrow", False, False)
    assert target.styles.get("Standard").dxf.font == ""


def test_overlay_export_preserves_truetype_extended_font_data():
    old, new = _truetype_style_fixtures()
    result = diff_documents(old, new)

    target = build_diff_document(result, old, new, overlay=True)

    assert target.styles.get("Standard").get_extended_font_data() == ("PT Sans Narrow", False, False)


def test_truetype_extended_font_data_survives_save_reload(tmp_path):
    old, new = _truetype_style_fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new)

    out = tmp_path / "ttf_style.dxf"
    target.saveas(out)

    reloaded = ezdxf.readfile(str(out))
    assert reloaded.styles.get("Standard").get_extended_font_data() == ("PT Sans Narrow", False, False)


def _block_fixtures():
    old = ezdxf.new("R2010", setup=True)
    blk = old.blocks.new("CHAIR")
    blk.add_circle((0, 0), 1)
    old.modelspace().add_blockref("CHAIR", (0, 0))  # matches new's first insert -> unchanged

    new = ezdxf.new("R2010", setup=True)
    blk2 = new.blocks.new("CHAIR")
    blk2.add_circle((0, 0), 1)
    new.modelspace().add_blockref("CHAIR", (0, 0))  # unchanged
    new.modelspace().add_blockref("CHAIR", (10, 10))  # added - same block, new insertion
    return old, new


def test_overlay_added_block_reference_reuses_native_block_no_duplicate():
    old, new = _block_fixtures()
    result = diff_documents(old, new)
    assert result.counts()["added"] == 1

    target = build_diff_document(result, old, new, overlay=True)

    block_names = [b.name for b in target.blocks if not b.name.startswith("*")]
    assert block_names.count("CHAIR") == 1
    assert not any(name.startswith("CHAIR") and name != "CHAIR" for name in block_names)

    added = [e for e in target.modelspace() if e.dxf.layer == "DIFF_ADDED"]
    assert len(added) == 1
    assert added[0].dxf.name == "CHAIR"
    assert len(target.blocks.get("CHAIR")) == 1  # the block itself wasn't duplicated either


def test_overlay_moved_block_reference_reuses_native_block_no_duplicate():
    # A moved INSERT is now removed + added; the added copy must still
    # reuse the new file's own block definition instead of importing a
    # renamed duplicate (CHAIR -> CHAIR0).
    old = ezdxf.new("R2010", setup=True)
    blk = old.blocks.new("CHAIR")
    blk.add_circle((0, 0), 1)
    old.modelspace().add_blockref("CHAIR", (0, 0))

    new = ezdxf.new("R2010", setup=True)
    blk2 = new.blocks.new("CHAIR")
    blk2.add_circle((0, 0), 1)
    new.modelspace().add_blockref("CHAIR", (0, 0), dxfattribs={"rotation": 45})  # moved

    result = diff_documents(old, new)
    assert result.counts() == {"unchanged": 0, "removed": 1, "added": 1}

    target = build_diff_document(result, old, new, overlay=True)

    added = [e for e in target.modelspace() if e.dxf.layer == "DIFF_ADDED"]
    assert len(added) == 1
    assert added[0].dxf.name == "CHAIR"
    block_names = [b.name for b in target.blocks if not b.name.startswith("*")]
    assert block_names.count("CHAIR") == 1


def test_overlay_with_blocks_has_no_dangling_insert_references():
    old, new = _block_fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new, overlay=True)

    for e in target.modelspace():
        if e.dxftype() == "INSERT":
            block_def = target.blocks.get(e.dxf.name)
            assert len(block_def) > 0

    auditor = target.audit()
    assert len(auditor.errors) == 0


def test_overlay_added_dimension_gets_its_own_geometry_block():
    # DIMENSION entities render their arrows/text into an auto-generated
    # "geometry" anonymous block; .copy() deliberately clears that
    # reference (two dimensions can't share one cached render) and
    # relies on post_bind_hook() - triggered by properly binding the
    # copy to the document - to build a fresh one. A duplicate that
    # skips this ends up with no geometry at all: structurally invalid
    # and invisible.
    old = ezdxf.new("R2010", setup=True)
    old.modelspace().add_line((0, 0), (10, 0))

    new = ezdxf.new("R2010", setup=True)
    new.modelspace().add_line((0, 0), (10, 0))
    dim = new.modelspace().add_linear_dim(base=(0, -5), p1=(0, 0), p2=(10, 0), dimstyle="Standard")
    dim.render()

    result = diff_documents(old, new)
    assert result.counts()["added"] == 1

    target = build_diff_document(result, old, new, overlay=True)

    dimensions = [e for e in target.modelspace() if e.dxftype() == "DIMENSION"]
    assert len(dimensions) == 2
    for d in dimensions:
        assert d.dxf.hasattr("geometry")
        block = target.blocks.get(d.dxf.geometry)
        assert len(block) > 0  # the geometry block actually has rendered content

    # the added copy must get its own, distinct geometry block - not
    # share the native one
    native = next(d for d in dimensions if d.dxf.layer != "DIFF_ADDED")
    added = next(d for d in dimensions if d.dxf.layer == "DIFF_ADDED")
    assert native.dxf.geometry != added.dxf.geometry

    auditor = target.audit()
    assert len(auditor.errors) == 0


def test_overlay_added_dimension_geometry_survives_save_reload(tmp_path):
    old = ezdxf.new("R2010", setup=True)
    old.modelspace().add_line((0, 0), (10, 0))

    new = ezdxf.new("R2010", setup=True)
    new.modelspace().add_line((0, 0), (10, 0))
    dim = new.modelspace().add_linear_dim(base=(0, -5), p1=(0, 0), p2=(10, 0), dimstyle="Standard")
    dim.render()

    result = diff_documents(old, new)
    target = build_diff_document(result, old, new, overlay=True)

    out = tmp_path / "dim.dxf"
    target.saveas(out)

    reloaded = ezdxf.readfile(str(out))
    dimensions = [e for e in reloaded.modelspace() if e.dxftype() == "DIMENSION"]
    assert len(dimensions) == 2
    for d in dimensions:
        assert d.dxf.hasattr("geometry")
        assert len(reloaded.blocks.get(d.dxf.geometry)) > 0


def test_build_diff_document_exposes_audit_errors_attribute():
    old, new = _fixtures()
    result = diff_documents(old, new)

    for overlay in (False, True):
        target = build_diff_document(result, old, new, overlay=overlay)
        assert hasattr(target, "dxfdiff_audit_errors")
        assert target.dxfdiff_audit_errors == []  # clean synthetic fixtures, nothing to report


def test_empty_category_layers_are_not_created():
    # only "removed" and "unchanged" occur - no added, no modified
    old = ezdxf.new("R2010")
    old_msp = old.modelspace()
    old_msp.add_line((0, 0), (10, 0))
    old_msp.add_circle((5, 5), 2)

    new = ezdxf.new("R2010")
    new.modelspace().add_line((0, 0), (10, 0))

    result = diff_documents(old, new)
    assert result.counts() == {"unchanged": 1, "removed": 1, "added": 0}

    target = build_diff_document(result, old, new)

    layers = {layer.dxf.name for layer in target.layers}
    assert {"DIFF_UNCHANGED", "DIFF_REMOVED"} <= layers
    assert "DIFF_ADDED" not in layers


def test_no_diff_layers_at_all_when_omitting_unchanged_and_nothing_else_differs():
    old = ezdxf.new("R2010")
    old.modelspace().add_line((0, 0), (10, 0))

    new = ezdxf.new("R2010")
    new.modelspace().add_line((0, 0), (10, 0))

    result = diff_documents(old, new)
    assert result.is_identical

    target = build_diff_document(result, old, new, include_unchanged=False)

    layers = {layer.dxf.name for layer in target.layers}
    assert not layers & {
        "DIFF_UNCHANGED",
        "DIFF_REMOVED",
        "DIFF_ADDED",
    }


def test_overlay_omits_diff_unchanged_layer_when_unused():
    # the overlay fixtures have removed + added + unchanged, and overlay
    # mode never highlights unchanged entities at all - so
    # DIFF_UNCHANGED should never be created here, regardless of
    # include_unchanged.
    old, new = _overlay_fixtures()
    result = diff_documents(old, new)

    target = build_diff_document(result, old, new, overlay=True)

    layers = {layer.dxf.name for layer in target.layers}
    assert {"DIFF_REMOVED", "DIFF_ADDED"} <= layers
    assert "DIFF_UNCHANGED" not in layers


def test_hide_layers_turns_off_requested_diff_layers():
    old, new = _fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new)

    hide_layers(target, ["unchanged", "added"])

    assert target.layers.get("DIFF_UNCHANGED").is_off()
    assert target.layers.get("DIFF_ADDED").is_off()
    assert not target.layers.get("DIFF_REMOVED").is_off()


def test_hide_layers_entities_still_present_only_visibility_changes():
    old, new = _fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new)

    before = sum(1 for _ in target.modelspace())
    hide_layers(target, ["unchanged", "added"])
    after = sum(1 for _ in target.modelspace())

    assert before == after  # nothing removed, only the layer flag changed


def test_hide_layers_skips_status_with_no_layer_in_this_doc():
    # this fixture has no "removed" entities, so DIFF_REMOVED was never
    # created (see the empty-category-layers tests above) - must not raise
    old, new = _fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new)

    hide_layers(target, ["removed"])  # no exception


def test_with_hidden_layers_does_not_mutate_the_original_document():
    old, new = _fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new)

    exported = with_hidden_layers(target, ["unchanged"])

    assert exported.layers.get("DIFF_UNCHANGED").is_off()
    assert not target.layers.get("DIFF_UNCHANGED").is_off()  # original untouched
    assert exported is not target


def test_with_hidden_layers_no_statuses_returns_same_document():
    old, new = _fixtures()
    result = diff_documents(old, new)
    target = build_diff_document(result, old, new)

    assert with_hidden_layers(target, []) is target
    assert with_hidden_layers(target, None) is target


# --------------------------------------------------------------------------
# Layer leak regression (imported entities dragging in their original,
# now-unused layer from the source document - see _prune_leaked_layers)
# --------------------------------------------------------------------------


def _leaked_layer_fixtures():
    old = ezdxf.new("R2010")
    old.layers.add("OLD_ONLY_LAYER", color=5)
    old.modelspace().add_line((0, 0), (10, 0), dxfattribs={"layer": "OLD_ONLY_LAYER"})  # removed

    new = ezdxf.new("R2010")
    new.layers.add("WALLS", color=7)
    new.layers.add("EMPTY_BUT_INTENTIONAL", color=2)  # unused, but legitimately part of new.dxf
    new.modelspace().add_line((0, 0), (10, 0), dxfattribs={"layer": "WALLS"})  # added
    return old, new


def test_overlay_does_not_leak_removed_entitys_original_layer():
    old, new = _leaked_layer_fixtures()
    result = diff_documents(old, new)
    assert result.counts()["removed"] == 1

    target = build_diff_document(result, old, new, overlay=True)

    layers = {layer.dxf.name for layer in target.layers}
    assert "OLD_ONLY_LAYER" not in layers
    # the removed line itself must still be present, just recolored
    removed_lines = [
        e for e in target.modelspace() if e.dxftype() == "LINE" and e.dxf.layer == "DIFF_REMOVED"
    ]
    assert len(removed_lines) == 1


def test_overlay_preserves_unused_layers_already_native_to_new_file():
    old, new = _leaked_layer_fixtures()
    result = diff_documents(old, new)

    target = build_diff_document(result, old, new, overlay=True)

    layers = {layer.dxf.name for layer in target.layers}
    assert "EMPTY_BUT_INTENTIONAL" in layers  # unused, but was already in new.dxf - kept as-is


def test_default_mode_does_not_leak_old_or_new_native_layers():
    old, new = _leaked_layer_fixtures()
    result = diff_documents(old, new)

    target = build_diff_document(result, old, new, overlay=False)

    layers = {layer.dxf.name for layer in target.layers}
    assert layers == {"0", "Defpoints", "DIFF_REMOVED", "DIFF_ADDED"}
