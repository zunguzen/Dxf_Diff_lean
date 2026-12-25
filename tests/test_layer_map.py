"""layer_map: layer normalization in the diff signature (docs/design/layer-map.md).

Documents are not modified; renamed layers compare as unchanged; filters
keep operating on the original layers.
"""
import ezdxf

from dxfdiff.core import diff_documents

RENAME = {"КР": "0", "ВК": "Сантех_оборудование"}


def layer_map(name):
    return RENAME.get(name, name)


def make_doc(layer, n=3):
    doc = ezdxf.new("R2010")
    if layer != "0":
        doc.layers.add(layer)
    for i in range(n):
        doc.modelspace().add_line((i, 0), (i, 10), dxfattribs={"layer": layer})
    return doc


def test_renamed_layer_unchanged_with_map():
    old = make_doc("КР")
    new = make_doc("0")
    result = diff_documents(old, new, layer_map=layer_map)
    assert result.counts() == {"unchanged": 3, "removed": 0, "added": 0}


def test_renamed_layer_removed_added_without_map():
    old = make_doc("КР")
    new = make_doc("0")
    result = diff_documents(old, new)
    assert result.counts() == {"unchanged": 0, "removed": 3, "added": 3}


def test_documents_not_modified_by_map():
    old = make_doc("КР")
    new = make_doc("0")
    diff_documents(old, new, layer_map=layer_map)
    assert all(e.dxf.layer == "КР" for e in old.modelspace())
    assert all(e.dxf.layer == "0" for e in new.modelspace())


def test_map_with_unchanged_names():
    doc_a = make_doc("0", n=2)
    doc_b = make_doc("0", n=2)
    result = diff_documents(doc_a, doc_b, layer_map=layer_map)
    assert result.counts() == {"unchanged": 2, "removed": 0, "added": 0}


def test_map_composes_with_ignore_layers():
    old = make_doc("КР")
    new = make_doc("0")
    # DIFF_* layers are ignored on the ORIGINAL layer (pre-map), as before
    old.modelspace().add_line((0, 0), (1, 1), dxfattribs={"layer": "DIFF_ADDED"})
    new.modelspace().add_line((0, 0), (1, 1), dxfattribs={"layer": "DIFF_REMOVED"})
    result = diff_documents(old, new, layer_map=layer_map,
                            ignore_layers=["DIFF_UNCHANGED", "DIFF_REMOVED",
                                           "DIFF_ADDED"])
    assert result.counts() == {"unchanged": 3, "removed": 0, "added": 0}


def test_map_composes_with_ignore_entity_types():
    old = make_doc("КР", n=2)
    new = make_doc("0", n=2)
    old.modelspace().add_circle((0, 0), 5, dxfattribs={"layer": "КР"})
    new.modelspace().add_circle((0, 0), 5, dxfattribs={"layer": "0"})
    result = diff_documents(old, new, layer_map=layer_map,
                            ignore_entity_types=["CIRCLE"])
    assert result.counts() == {"unchanged": 2, "removed": 0, "added": 0}


def test_map_as_dict_get_closure():
    # the documented consumer pattern: unknowns pass through
    old = make_doc("APRandom")
    new = make_doc("APRandom")
    result = diff_documents(old, new, layer_map=RENAME.get)
    assert result.counts() == {"unchanged": 3, "removed": 0, "added": 0}
