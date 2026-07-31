import ezdxf
import pytest

import math
import random

from dxfdiff.core import (
    UNBOUNDED_GROUP_WARN_THRESHOLD,
    _generate_candidates,
    diff_documents,
    diff_entities,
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


def test_max_move_distance_splits_far_apart_entities():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_circle((0, 0), 5, dxfattribs={"layer": "0"})
    new_msp.add_circle((1000, 1000), 5, dxfattribs={"layer": "0"})

    result = diff_documents(old, new, max_move_distance=10)

    assert result.counts() == {"unchanged": 0, "removed": 1, "added": 1, "modified": 0}


# --------------------------------------------------------------------------
# _generate_candidates (KD-tree candidate generation)
# --------------------------------------------------------------------------


def _brute_force_candidates(old_centers, new_centers, max_move_distance):
    return sorted(
        (round(math.dist(oc, nc), 9), oi, ni)
        for oi, oc in enumerate(old_centers)
        for ni, nc in enumerate(new_centers)
        if max_move_distance is None or math.dist(oc, nc) <= max_move_distance
    )


def test_generate_candidates_includes_pair_exactly_at_cutoff():
    old_centers = [(0.0, 0.0, 0.0)]
    new_centers = [(3.0, 4.0, 0.0)]  # distance is exactly 5.0

    candidates = _generate_candidates(old_centers, new_centers, 5.0)

    assert candidates == [(5.0, 0, 0)]


def test_generate_candidates_excludes_pair_just_beyond_cutoff():
    old_centers = [(0.0, 0.0, 0.0)]
    new_centers = [(3.0, 4.0, 0.0)]  # distance is exactly 5.0

    candidates = _generate_candidates(old_centers, new_centers, 4.999999)

    assert candidates == []


def test_generate_candidates_matches_brute_force_enumeration():
    """KD-tree-based candidate generation must find exactly the same
    pairs as the naive nested-loop it replaced, for both a finite
    cutoff and the unbounded (None/inf) fallback path."""
    rng = random.Random(42)
    old_centers = [(rng.uniform(0, 20), rng.uniform(0, 20), 0.0) for _ in range(40)]
    new_centers = [(rng.uniform(0, 20), rng.uniform(0, 20), 0.0) for _ in range(35)]

    for cutoff in (0.0, 1.5, 5.0, 100.0, None, math.inf):
        got = sorted(
            (round(d, 9), oi, ni)
            for d, oi, ni in _generate_candidates(old_centers, new_centers, cutoff)
        )
        expected = _brute_force_candidates(old_centers, new_centers, cutoff)
        assert got == expected, f"mismatch at cutoff={cutoff}"


def test_generate_candidates_unbounded_cutoff_returns_full_cross_product():
    old_centers = [(0.0, 0.0, 0.0), (10.0, 10.0, 0.0)]
    new_centers = [(0.0, 0.0, 0.0), (1000.0, 1000.0, 0.0)]

    for cutoff in (None, math.inf):
        candidates = _generate_candidates(old_centers, new_centers, cutoff)
        assert len(candidates) == len(old_centers) * len(new_centers)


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
    assert atomic.counts() == {"unchanged": 1, "removed": 0, "added": 0, "modified": 0}

    # exploded: the circle's radius change is now visible as "modified"
    exploded = diff_documents(old, new, explode_blocks=True)
    assert exploded.counts() == {"unchanged": 0, "removed": 0, "added": 0, "modified": 1}
    old_e, new_e = exploded.modified[0]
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


# --------------------------------------------------------------------------
# Optimal (Hungarian) matching
# --------------------------------------------------------------------------


def _lockstep_shift_docs():
    """Two entities shifted upward together by 0.9 in lockstep - the
    canonical case where greedy edge-sorted matching commits to the
    single cheapest edge (B->A', distance 0.1) and gets stuck with the
    much worse leftover pairing (A->B', distance 1.9), while the
    globally optimal pairing is A->A' + B->B' (distance 0.9 each,
    total 1.8 vs greedy's 2.0)."""
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_circle((0, 0), 1.0)
    old_msp.add_circle((0, 1), 1.0)
    new_msp.add_circle((0, 0.9), 1.0)
    new_msp.add_circle((0, 1.9), 1.0)
    return old, new


def _pairing_by_y(result):
    return sorted(
        (round(o.dxf.center.y, 2), round(n.dxf.center.y, 2)) for o, n in result.modified
    )


def test_optimal_matching_recovers_lockstep_shift():
    old, new = _lockstep_shift_docs()

    result = diff_documents(old, new, matching="optimal", max_move_distance=100)

    assert _pairing_by_y(result) == [(0.0, 0.9), (1.0, 1.9)]


def test_greedy_matching_still_reproduces_original_suboptimal_pairing():
    old, new = _lockstep_shift_docs()

    result = diff_documents(old, new, matching="greedy", max_move_distance=100)

    assert _pairing_by_y(result) == [(0.0, 1.9), (1.0, 0.9)]


def test_optimal_is_the_default_matching_mode():
    old, new = _lockstep_shift_docs()

    result = diff_documents(old, new, max_move_distance=100)

    assert _pairing_by_y(result) == [(0.0, 0.9), (1.0, 1.9)]


def test_optimal_matching_respects_max_move_distance_cutoff():
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_circle((0, 0), 5, dxfattribs={"layer": "0"})
    new_msp.add_circle((1000, 1000), 5, dxfattribs={"layer": "0"})

    result = diff_documents(old, new, matching="optimal", max_move_distance=10)

    assert result.counts() == {"unchanged": 0, "removed": 1, "added": 1, "modified": 0}


def test_optimal_matching_unequal_group_sizes():
    old, old_msp = _doc()
    new, new_msp = _doc()
    for x in range(3):
        old_msp.add_circle((x * 10, 0), 1.0)
    for x in range(5):
        new_msp.add_circle((x * 10, 0.1), 1.0)

    result = diff_documents(old, new, matching="optimal", max_move_distance=1)

    counts = result.counts()
    assert counts["modified"] == 3
    assert counts["removed"] == 0
    assert counts["added"] == 2


def test_optimal_matching_matches_greedy_on_simple_fixtures():
    """With no ties/adversarial ordering, optimal and greedy should
    agree - the algorithms only diverge on genuinely adversarial cases
    like the lockstep shift above."""
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "WALLS"})
    new_msp.add_line((0, 1), (10, 1), dxfattribs={"layer": "WALLS"})

    optimal_result = diff_documents(old, new, matching="optimal")
    greedy_result = diff_documents(old, new, matching="greedy")

    assert optimal_result.counts() == greedy_result.counts() == {
        "unchanged": 0,
        "removed": 0,
        "added": 0,
        "modified": 1,
    }


def test_matching_none_reports_leftovers_as_removed_and_added_not_modified():
    old, new = _lockstep_shift_docs()

    result = diff_documents(old, new, matching="none", max_move_distance=100)

    assert result.counts() == {"unchanged": 0, "removed": 2, "added": 2, "modified": 0}


def test_matching_none_still_detects_unchanged_entities():
    # exact-signature matching happens before the matching-mode branch,
    # so it's unaffected by matching="none".
    old, old_msp = _doc()
    new, new_msp = _doc()
    old_msp.add_line((0, 0), (10, 0))
    new_msp.add_line((0, 0), (10, 0))
    old_msp.add_circle((5, 5), 1)  # only in old -> removed
    new_msp.add_circle((5, 5.05), 1)  # only in new -> added (not paired as modified)

    result = diff_documents(old, new, matching="none")

    assert result.counts() == {"unchanged": 1, "removed": 1, "added": 1, "modified": 0}


def test_matching_none_never_triggers_oversized_or_unbounded_warnings():
    old, old_msp = _doc()
    new, new_msp = _doc()
    for i in range(400):
        old_msp.add_circle((i, 0), 0.1, dxfattribs={"layer": "GRID"})
        new_msp.add_circle((i, 1), 0.1, dxfattribs={"layer": "GRID"})

    result = diff_documents(
        old, new, matching="none", max_move_distance=math.inf, optimal_match_limit=1
    )

    assert result.oversized_groups == []
    assert result.unbounded_groups == []
    assert result.counts() == {"unchanged": 0, "removed": 400, "added": 400, "modified": 0}


def test_oversized_component_falls_back_to_greedy_with_warning():
    # All old/new circles mutually within max_move_distance of each other,
    # so the whole group forms a single connected component in the
    # eligibility graph, larger than optimal_match_limit.
    old, old_msp = _doc()
    new, new_msp = _doc()
    n = 6
    for x in range(n):
        old_msp.add_circle((x, 0), 1.0, dxfattribs={"layer": "GRID"})
        new_msp.add_circle((x, 0.3), 1.0, dxfattribs={"layer": "GRID"})

    result = diff_documents(
        old, new, matching="optimal", max_move_distance=20, optimal_match_limit=2
    )

    assert result.counts()["modified"] == n
    assert result.oversized_groups == [("CIRCLE", "GRID", n)]


def test_oversized_component_fallback_not_triggered_below_limit():
    old, new = _lockstep_shift_docs()

    result = diff_documents(
        old, new, matching="optimal", max_move_distance=100, optimal_match_limit=500
    )

    assert result.oversized_groups == []


def test_unbounded_cutoff_warns_for_large_group():
    # side length large enough that old_count * new_count clears
    # UNBOUNDED_GROUP_WARN_THRESHOLD
    side = int(UNBOUNDED_GROUP_WARN_THRESHOLD**0.5) + 5
    old, old_msp = _doc()
    new, new_msp = _doc()
    for i in range(side):
        old_msp.add_circle((i, 0), 0.1, dxfattribs={"layer": "GRID"})
        new_msp.add_circle((i, 1), 0.1, dxfattribs={"layer": "GRID"})

    result = diff_documents(old, new, matching="greedy", max_move_distance=math.inf)

    assert result.unbounded_groups == [("CIRCLE", "GRID", side, side)]


def test_unbounded_cutoff_no_warning_for_small_group():
    old, old_msp = _doc()
    new, new_msp = _doc()
    for i in range(10):
        old_msp.add_circle((i, 0), 0.1, dxfattribs={"layer": "GRID"})
        new_msp.add_circle((i, 1), 0.1, dxfattribs={"layer": "GRID"})

    result = diff_documents(old, new, matching="greedy", max_move_distance=math.inf)

    assert result.unbounded_groups == []


def test_unbounded_cutoff_no_warning_with_finite_cutoff():
    old, new = _lockstep_shift_docs()

    result = diff_documents(old, new, matching="greedy", max_move_distance=100)

    assert result.unbounded_groups == []
