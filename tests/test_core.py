import ezdxf
import pytest

from dxfdiff.core import diff_documents, diff_entities, entity_signature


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
    assert result.counts() == {"unchanged": 1, "removed": 0, "added": 0, "modified": 0}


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


def test_moved_entity_is_modified_not_add_and_remove():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "WALLS"})
    new_msp.add_line((0, 1), (10, 1), dxfattribs={"layer": "WALLS"})

    result = diff_documents(old, new)

    assert result.counts() == {"unchanged": 0, "removed": 0, "added": 0, "modified": 1}


def test_text_content_change_is_modified():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_text("Hello", dxfattribs={"insert": (0, 0)})
    new_msp.add_text("Hello World", dxfattribs={"insert": (0, 0)})

    result = diff_documents(old, new)

    assert result.counts()["modified"] == 1
    old_e, new_e = result.modified[0]
    assert old_e.dxf.text == "Hello"
    assert new_e.dxf.text == "Hello World"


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
    assert result.counts()["removed"] + result.counts()["modified"] == 1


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


def test_max_move_distance_splits_far_apart_entities():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_circle((0, 0), 5, dxfattribs={"layer": "0"})
    new_msp.add_circle((1000, 1000), 5, dxfattribs={"layer": "0"})

    result = diff_documents(old, new, max_move_distance=10)

    assert result.counts() == {"unchanged": 0, "removed": 1, "added": 1, "modified": 0}


def test_signature_ignores_handle_differs_by_geometry():
    old, old_msp = _doc()
    a = old_msp.add_line((0, 0), (1, 1))
    b = old_msp.add_line((0, 0), (1, 1))
    assert entity_signature(a) == entity_signature(b)
    c = old_msp.add_line((0, 0), (2, 2))
    assert entity_signature(a) != entity_signature(c)
