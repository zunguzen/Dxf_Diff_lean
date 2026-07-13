"""Human-readable and JSON reporting helpers for a DiffResult."""

from __future__ import annotations

from .core import DiffResult, describe_entity, modification_summary


def to_dict(diff_result: DiffResult, old_path: str, new_path: str, precision: int) -> dict:
    return {
        "old": str(old_path),
        "new": str(new_path),
        "precision": precision,
        "identical": diff_result.is_identical,
        "summary": diff_result.counts(),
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
