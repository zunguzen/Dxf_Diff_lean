import ezdxf

from dxfdiff_lean.core import diff_documents
from dxfdiff_lean.report import lopsided_warning_text, to_dict


def _doc():
    doc = ezdxf.new("R2010")
    return doc, doc.modelspace()


def test_lopsided_warning_text_none_for_balanced_diff():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (1, 1))
    new_msp.add_line((0, 0), (1, 1))

    result = diff_documents(old, new)

    assert lopsided_warning_text(result) is None


def test_lopsided_warning_text_mentions_counts():
    old, old_msp = _doc()
    new, _new_msp = _doc()
    old_msp.add_line((0, 0), (1, 1))

    result = diff_documents(old, new)
    text = lopsided_warning_text(result)

    assert text is not None
    assert "old=1" in text
    assert "new=0" in text


def test_to_dict_includes_totals_and_warning():
    old, old_msp = _doc()
    new, _new_msp = _doc()
    old_msp.add_line((0, 0), (1, 1))

    result = diff_documents(old, new)
    report = to_dict(result, "old.dxf", "new.dxf", precision=4)

    assert report["totals"] == {"old": 1, "new": 0}
    assert report["warning"] is not None


def test_to_dict_warning_is_none_when_balanced():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (1, 1))
    new_msp.add_line((0, 0), (1, 1))

    result = diff_documents(old, new)
    report = to_dict(result, "old.dxf", "new.dxf", precision=4)

    assert report["warning"] is None


def test_to_dict_lists_removed_and_added_entities():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_text("Hello", dxfattribs={"insert": (0, 0)})
    new_msp.add_text("Hello World", dxfattribs={"insert": (0, 0)})

    result = diff_documents(old, new)
    report = to_dict(result, "old.dxf", "new.dxf", precision=4)

    assert report["summary"] == {"unchanged": 0, "removed": 1, "added": 1}
    assert len(report["removed"]) == 1
    assert len(report["added"]) == 1
    assert "modified" not in report
