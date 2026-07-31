"""Human-readable and JSON reporting helpers for a DiffResult."""

from __future__ import annotations

from typing import Optional

from .core import DiffResult, describe_entity, modification_summary

_LOPSIDED_WARNING_TEMPLATES = {
    "zero": (
        "one file loaded with 0 comparable entities (old={old}, new={new}); "
        "it may not have loaded fully (missing xrefs, content on a different "
        "layout/paperspace, or a failed DWG conversion) rather than the "
        "drawing actually being empty"
    ),
    "ratio": (
        "old file has {old} comparable entities but new has only {new} "
        "({ratio}% of old) - this looks like a loading problem (missing "
        "xrefs, content on a different layout/paperspace, or an incomplete "
        "DWG conversion) rather than an actual large-scale drawing change"
    ),
}


def lopsided_warning_text(diff_result: DiffResult) -> Optional[str]:
    """English text for DiffResult.lopsided_warning(), or None."""
    warning = diff_result.lopsided_warning()
    if warning is None:
        return None
    kind, kwargs = warning
    return _LOPSIDED_WARNING_TEMPLATES[kind].format(**kwargs)


def oversized_groups_text(diff_result: DiffResult) -> list:
    """English text for each entry in DiffResult.oversized_groups - a
    (type, layer) group whose --matching optimal solve had to fall back
    to greedy for one oversized connected component instead of solving
    it exactly, because it exceeded --optimal-match-limit."""
    return [
        f"group {dxftype}/{layer} has {size} entities in one connected "
        f"component, above --optimal-match-limit - fell back to greedy "
        f"matching for that component instead of solving it exactly"
        for dxftype, layer, size in diff_result.oversized_groups
    ]


def unbounded_groups_text(diff_result: DiffResult) -> list:
    """English text for each entry in DiffResult.unbounded_groups - a
    (type, layer) group large enough to be worth flagging that got
    matched with no effective --max-move-distance cutoff (disabled via
    None/inf), so every old x new pair had to be examined in full
    instead of using the KD-tree shortcut - this can be slow and
    memory-heavy for a large group."""
    return [
        f"group {dxftype}/{layer} has no effective --max-move-distance cutoff "
        f"and {old_count}x{new_count} candidate pairs were enumerated in full "
        f"- this can be slow and memory-heavy; consider setting a finite "
        f"--max-move-distance"
        for dxftype, layer, old_count, new_count in diff_result.unbounded_groups
    ]


def to_dict(diff_result: DiffResult, old_path: str, new_path: str, precision: int) -> dict:
    return {
        "old": str(old_path),
        "new": str(new_path),
        "precision": precision,
        "identical": diff_result.is_identical,
        "summary": diff_result.counts(),
        "totals": diff_result.totals(),
        "warning": lopsided_warning_text(diff_result),
        "oversized_groups_warnings": oversized_groups_text(diff_result),
        "unbounded_groups_warnings": unbounded_groups_text(diff_result),
        "removed": [describe_entity(e) for e in diff_result.removed],
        "added": [describe_entity(e) for e in diff_result.added],
        "modified": [modification_summary(o, n) for o, n in diff_result.modified],
    }


def format_text_report(diff_result: DiffResult, max_items: int = 25) -> str:
    counts = diff_result.counts()
    lines = [
        "DXF diff summary",
        "-----------------",
        f"  unchanged : {counts['unchanged']}",
        f"  removed   : {counts['removed']}  (present only in the old file)",
        f"  added     : {counts['added']}  (present only in the new file)",
        f"  modified  : {counts['modified']}  (matched but changed)",
    ]

    def _section(title, items, fmt):
        if not items:
            return
        lines.append("")
        lines.append(f"{title}:")
        shown = items[:max_items]
        for item in shown:
            lines.append(f"  - {fmt(item)}")
        remaining = len(items) - len(shown)
        if remaining > 0:
            lines.append(f"  ... and {remaining} more")

    _section("Removed", diff_result.removed, describe_entity)
    _section("Added", diff_result.added, describe_entity)
    _section("Modified", diff_result.modified, lambda pair: modification_summary(*pair))

    if diff_result.is_identical:
        lines.append("")
        lines.append("Drawings are geometrically identical (within tolerance).")

    return "\n".join(lines)
