import ezdxf

from dxfdiff_lean.core import (
    diff_documents,
    entity_signature,
    extract_entities,
)


def _doc():
    doc = ezdxf.new("R2010")
    return doc, doc.modelspace()


def test_identical_documents_are_all_unchanged():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (10, 0))
    new_msp.add_line((0, 0), (10, 0))

    result = diff_documents(old, new)

    assert result.is_identical
    assert result.counts() == {"unchanged": 1, "removed": 0, "added": 0}


def test_added_entity_detected():
    old, old_msp = _doc()
    new, new_msp = _doc()
    new_msp.add_circle((0, 0), 5)

    result = diff_documents(old, new)

    assert result.counts()["added"] == 1
    assert result.counts()["removed"] == 0
    assert not result.is_identical


def test_removed_entity_detected():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_circle((0, 0), 5)

    result = diff_documents(old, new)

    assert result.counts()["removed"] == 1
    assert result.counts()["added"] == 0


def test_moved_entity_is_removed_and_added():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "WALLS"})
    new_msp.add_line((0, 1), (10, 1), dxfattribs={"layer": "WALLS"})

    result = diff_documents(old, new)

    assert result.counts() == {"unchanged": 0, "removed": 1, "added": 1}


def test_text_content_change_is_removed_and_added():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_text("Hello", dxfattribs={"insert": (0, 0)})
    new_msp.add_text("Hello World", dxfattribs={"insert": (0, 0)})

    result = diff_documents(old, new)

    assert result.counts() == {"unchanged": 0, "removed": 1, "added": 1}
    removed = [e for e in result.removed]
    added = [e for e in result.added]
    assert removed[0].dxf.text == "Hello"
    assert added[0].dxf.text == "Hello World"


def test_duplicate_entities_multiset_matching():
    old, old_msp = _doc()
    new, new_msp = _doc()
    for _ in range(3):
        old_msp.add_line((0, 0), (1, 1))
    for _ in range(2):
        new_msp.add_line((0, 0), (1, 1))

    result = diff_documents(old, new)

    # two of the three identical lines match as unchanged, one is left over
    assert result.counts()["unchanged"] == 2
    assert result.counts()["removed"] == 1


def test_precision_tolerance_absorbs_tiny_float_noise():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (10, 0))
    new_msp.add_line((0, 0), (10.0000001, 0))

    result = diff_documents(old, new, precision=4)

    assert result.is_identical


def test_layer_filter_excludes_other_layers():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (1, 1), dxfattribs={"layer": "KEEP"})
    old_msp.add_line((2, 2), (3, 3), dxfattribs={"layer": "SKIP"})
    new_msp.add_line((0, 0), (1, 1), dxfattribs={"layer": "KEEP"})

    result = diff_documents(old, new, ignore_layers=["SKIP"])

    assert result.is_identical


def test_entity_type_filter_includes_only_listed_types():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (1, 1))
    old_msp.add_circle((5, 5), 2)
    new_msp.add_line((0, 0), (1, 1))

    result = diff_documents(old, new, entity_types=["LINE"])

    assert result.is_identical


def test_ignore_entity_types_excludes_listed_types():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (1, 1))
    old_msp.add_hatch(color=1)
    new_msp.add_line((0, 0), (1, 1))

    result = diff_documents(old, new, ignore_entity_types=["HATCH"])

    assert result.is_identical


def test_ignore_entity_types_is_case_insensitive():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (1, 1))
    old_msp.add_hatch(color=1)
    new_msp.add_line((0, 0), (1, 1))

    result = diff_documents(old, new, ignore_entity_types=["hatch"])

    assert result.is_identical


def test_ignore_entity_types_does_not_affect_other_types():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (1, 1))
    old_msp.add_circle((5, 5), 2)
    new_msp.add_line((0, 0), (1, 1))

    result = diff_documents(old, new, ignore_entity_types=["HATCH"])

    assert result.counts()["removed"] == 1  # the circle is still compared


def test_signature_ignores_handle_differs_by_geometry():
    old, old_msp = _doc()
    a = old_msp.add_line((0, 0), (1, 1))
    b = old_msp.add_line((0, 0), (1, 1))
    assert entity_signature(a) == entity_signature(b)
    c = old_msp.add_line((0, 0), (2, 2))
    assert entity_signature(a) != entity_signature(c)


def test_totals_reflect_each_sides_entity_count():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (1, 1))  # unchanged
    old_msp.add_line((2, 2), (3, 3))  # removed
    new_msp.add_line((0, 0), (1, 1))  # unchanged
    new_msp.add_line((9, 9), (8, 8))  # added

    result = diff_documents(old, new)

    assert result.totals() == {"old": 2, "new": 2}


def test_lopsided_warning_none_for_balanced_diff():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (1, 1))
    new_msp.add_line((0, 0), (1, 1))
    new_msp.add_line((9, 9), (8, 8))

    result = diff_documents(old, new)

    assert result.lopsided_warning() is None


def test_lopsided_warning_zero_when_one_side_empty():
    old, old_msp = _doc()
    new, _new_msp = _doc()
    old_msp.add_line((0, 0), (1, 1))

    result = diff_documents(old, new)

    assert result.lopsided_warning() == ("zero", {"old": 1, "new": 0})


def test_lopsided_warning_ratio_for_imbalanced_sides():
    old, old_msp = _doc()
    new, new_msp = _doc()
    for i in range(20):
        old_msp.add_line((i, 0), (i, 1))
    new_msp.add_line((0, 0), (1, 1))  # matches one of old's lines -> 1 unchanged, 19 removed

    result = diff_documents(old, new)

    kind, kwargs = result.lopsided_warning()
    assert kind == "ratio"
    assert kwargs["old"] == 20
    assert kwargs["new"] == 1


def test_lopsided_warning_both_empty_is_none():
    old, _ = _doc()
    new, _ = _doc()

    result = diff_documents(old, new)

    assert result.totals() == {"old": 0, "new": 0}
    assert result.lopsided_warning() is None


def test_explode_blocks_disabled_by_default():
    old, old_msp = _doc()
    blk = old.blocks.new("ROOM")
    blk.add_circle((2, 2), 1, dxfattribs={"layer": "FIXTURES"})
    old_msp.add_blockref("ROOM", (0, 0))

    entities = extract_entities(old)

    assert [e.dxftype() for e in entities] == ["INSERT"]


def test_explode_blocks_reveals_change_inside_block_definition():
    old, old_msp = _doc()
    blk = old.blocks.new("ROOM")
    blk.add_circle((2, 2), 1, dxfattribs={"layer": "FIXTURES"})
    old_msp.add_blockref("ROOM", (0, 0))

    new, new_msp = _doc()
    blk2 = new.blocks.new("ROOM")
    blk2.add_circle((2, 2), 1.5, dxfattribs={"layer": "FIXTURES"})  # radius changed
    new_msp.add_blockref("ROOM", (0, 0))

    # atomic: the INSERT itself is identical (same block name/position), so the
    # change hidden inside the block definition is invisible
    atomic = diff_documents(old, new)
    assert atomic.counts() == {"unchanged": 1, "removed": 0, "added": 0}

    # exploded: the circle's radius change is now visible as removed+added
    exploded = diff_documents(old, new, explode_blocks=True)
    assert exploded.counts() == {"unchanged": 0, "removed": 1, "added": 1}
    old_e = exploded.removed[0]
    new_e = exploded.added[0]
    assert old_e.dxftype() == "CIRCLE" and old_e.dxf.radius == 1
    assert new_e.dxftype() == "CIRCLE" and new_e.dxf.radius == 1.5


def test_explode_blocks_transforms_geometry_by_insert():
    old, old_msp = _doc()
    blk = old.blocks.new("ROOM")
    blk.add_line((0, 0), (1, 0))
    old_msp.add_blockref("ROOM", (100, 200))

    entities = extract_entities(old, explode_blocks=True)

    assert len(entities) == 1
    line = entities[0]
    assert line.dxftype() == "LINE"
    assert (line.dxf.start.x, line.dxf.start.y) == (100, 200)
    assert (line.dxf.end.x, line.dxf.end.y) == (101, 200)


def test_explode_blocks_layer_0_floats_to_insert_layer():
    old, old_msp = _doc()
    blk = old.blocks.new("ROOM")
    blk.add_line((0, 0), (1, 0), dxfattribs={"layer": "0"})  # floating layer
    blk.add_line((0, 1), (1, 1), dxfattribs={"layer": "FIXED"})  # explicit layer stays put
    old_msp.add_blockref("ROOM", (0, 0), dxfattribs={"layer": "ARCH"})

    entities = extract_entities(old, explode_blocks=True)
    layers = {e.dxf.layer for e in entities}

    assert layers == {"ARCH", "FIXED"}


def test_explode_blocks_handles_nested_inserts():
    old, old_msp = _doc()
    base = old.blocks.new("BASE")
    base.add_line((0, 0), (1, 0))
    outer = old.blocks.new("OUTER")
    outer.add_blockref("BASE", (10, 0))
    old_msp.add_blockref("OUTER", (100, 100))

    entities = extract_entities(old, explode_blocks=True)

    assert len(entities) == 1
    line = entities[0]
    assert line.dxftype() == "LINE"
    assert (round(line.dxf.start.x), round(line.dxf.start.y)) == (110, 100)


def test_explode_blocks_respects_layer_filter_on_exploded_geometry():
    old, old_msp = _doc()
    blk = old.blocks.new("ROOM")
    blk.add_line((0, 0), (1, 0), dxfattribs={"layer": "KEEP"})
    blk.add_line((0, 1), (1, 1), dxfattribs={"layer": "SKIP"})
    old_msp.add_blockref("ROOM", (0, 0))

    entities = extract_entities(old, explode_blocks=True, ignore_layers=["SKIP"])

    assert [e.dxf.layer for e in entities] == ["KEEP"]




def test_lockstep_shift_reports_all_four_entities():
    """Two entities shifted together still produce no pairing at all:
    both old copies are removed and both new copies are added."""
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_circle((0, 0), 1.0)
    old_msp.add_circle((0, 1), 1.0)
    new_msp.add_circle((0, 0.9), 1.0)
    new_msp.add_circle((0, 1.9), 1.0)

    result = diff_documents(old, new)

    assert result.counts() == {"unchanged": 0, "removed": 2, "added": 2}
    assert sorted(round(e.dxf.center.y, 2) for e in result.removed) == [0.0, 1.0]
    assert sorted(round(e.dxf.center.y, 2) for e in result.added) == [0.9, 1.9]


def test_removed_and_added_detected_alongside_unchanged():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (10, 0))
    new_msp.add_line((0, 0), (10, 0))
    old_msp.add_circle((5, 5), 1)  # only in old -> removed
    new_msp.add_circle((5, 5.05), 1)  # only in new -> added

    result = diff_documents(old, new)

    assert result.counts() == {"unchanged": 1, "removed": 1, "added": 1}
