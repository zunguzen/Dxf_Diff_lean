"""Command-line interface for dxfdiff.

Examples
--------
    dxfdiff old.dxf new.dxf -o diff.dxf --png diff.png
    dxfdiff compare old.dxf new.dxf --json report.json --quiet
    dxfdiff gui
    dxfdiff gui old.dxf new.dxf
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import ezdxf

from . import __version__
from .core import DEFAULT_OPTIMAL_MATCH_LIMIT, diff_documents
from .io_utils import SUPPORTED_DXF_VERSIONS, UnsupportedFileFormat, load_document, save_document
from .render import build_diff_document, render_to_file
from .report import (
    format_text_report,
    lopsided_warning_text,
    oversized_groups_text,
    to_dict,
    unbounded_groups_text,
)


def _split_csv(value):
    if not value:
        return None
    return [v.strip() for v in value.split(",") if v.strip()]


_PROGRESS_TEMPLATES = {
    "read_dxf": "Reading {name}...",
    "read_dwg": "Converting {name} via ODA File Converter...",
    "write_dxf": "Writing {name}...",
    "write_dwg": "Converting to {name} via ODA File Converter...",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dxfdiff",
        description="Graphical diff for DXF drawings: highlights added, "
        "removed and modified geometry between two .dxf files.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    compare = sub.add_parser("compare", help="Compare two DXF files")
    compare.add_argument("old", type=Path, help="Path to the original/old .dxf or .dwg file")
    compare.add_argument("new", type=Path, help="Path to the modified/new .dxf or .dwg file")
    compare.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Write the diff result as a .dxf or .dwg file "
        "(.dwg requires the ODA File Converter)",
    )
    compare.add_argument("--png", type=Path, help="Render the diff result to a PNG image")
    compare.add_argument("--svg", type=Path, help="Render the diff result to an SVG image")
    compare.add_argument(
        "--overlay",
        action="store_true",
        help="Write -o/--output as the full new file (every layer, block, style "
        "and entity preserved as-is) with the diff overlaid as extra DIFF_* "
        "layers, instead of a fresh document containing only the diffed "
        "entities. Turning off the DIFF_* layers in a CAD viewer then shows "
        "exactly the unmodified new file. --no-unchanged is ignored in this "
        "mode (unchanged entities are already native, no separate copy).",
    )
    compare.add_argument(
        "--dxf-version",
        choices=SUPPORTED_DXF_VERSIONS,
        default=None,
        help="DXF/DWG format version for -o/--output (default: the new file's own "
        "version, or R2018 for a fresh .dwg). Pick one matching your target CAD "
        "application's format generation - e.g. AutoCAD 2013-2017 all use R2013 "
        "and cannot open a newer-format file at all.",
    )
    compare.add_argument(
        "--precision",
        type=int,
        default=4,
        help="Decimal places used when comparing coordinates (default: 4)",
    )
    compare.add_argument(
        "--max-move-distance",
        type=float,
        default=None,
        help="Max centroid distance to still pair an entity as 'modified' "
        "instead of separate 'removed'+'added' (default: auto, "
        "10%% of the drawing's bounding-box diagonal)",
    )
    compare.add_argument(
        "--matching",
        choices=["greedy", "optimal", "none"],
        default="optimal",
        help="How leftover entities of the same type+layer are paired up as "
        "'modified': 'optimal' (default) finds the globally minimum-cost "
        "pairing (Hungarian algorithm); 'greedy' reproduces the original "
        "cheapest-edge-first heuristic, for A/B comparison or a regression "
        "workaround; 'none' skips pairing entirely, so every leftover is "
        "reported as removed/added and nothing is ever 'modified' - much "
        "cheaper if you only care about additions/removals, not moves/edits",
    )
    compare.add_argument(
        "--optimal-match-limit",
        type=int,
        default=DEFAULT_OPTIMAL_MATCH_LIMIT,
        help=f"With --matching optimal, per-component entity count above which "
        f"dxfdiff falls back to greedy matching for just that component instead "
        f"of solving it exactly (default: {DEFAULT_OPTIMAL_MATCH_LIMIT}); a "
        f"warning naming the affected group is printed/reported when this "
        f"triggers",
    )
    compare.add_argument("--layers", type=str, help="Comma-separated list of layers to include")
    compare.add_argument(
        "--ignore-layers", type=str, help="Comma-separated list of layers to exclude"
    )
    compare.add_argument(
        "--types",
        type=str,
        help="Comma-separated list of DXF entity types to include (e.g. LINE,CIRCLE)",
    )
    compare.add_argument(
        "--ignore-types",
        type=str,
        help="Comma-separated list of DXF entity types to exclude (e.g. HATCH,DIMENSION) - "
        "useful to skip entity types you don't need diffed at all",
    )
    compare.add_argument(
        "--include-paperspace", action="store_true", help="Also diff paperspace layouts"
    )
    compare.add_argument(
        "--explode-blocks",
        action="store_true",
        help="Compare each block reference's (INSERT) actual geometry instead of "
        "treating it as one atomic entity - needed to see changes made inside a "
        "block's definition rather than to its position/rotation/scale",
    )
    compare.add_argument(
        "--no-unchanged",
        action="store_true",
        help="Omit unchanged geometry from the DXF/image output (summary is unaffected)",
    )
    compare.add_argument(
        "--hide",
        type=str,
        help="Comma-separated diff categories to hide in the rendered image only: "
        "unchanged,removed,added,modified_old,modified_new",
    )
    compare.add_argument(
        "--hide-layers",
        type=str,
        help="Comma-separated diff categories whose DIFF_* layer is turned off by "
        "default in the exported -o/--output DXF/DWG file, instead of visible - "
        "entities stay in the file either way, a CAD viewer can toggle the layer "
        "back on: unchanged,removed,added,modified_old,modified_new",
    )
    compare.add_argument("--dpi", type=int, default=200, help="Raster export resolution")
    compare.add_argument("--bg", type=str, default="#FFFFFF", help="Background color of images")
    compare.add_argument("--json", type=Path, help="Write a machine-readable JSON report")
    compare.add_argument(
        "--max-list", type=int, default=25, help="Max items listed per category in the console"
    )
    compare.add_argument("-q", "--quiet", action="store_true", help="Suppress the console report")
    compare.add_argument(
        "--fail-on-diff",
        action="store_true",
        help="Exit with status 1 if any differences were found (useful in CI)",
    )

    gui = sub.add_parser("gui", help="Launch the graphical interface")
    gui.add_argument("old", nargs="?", type=Path, help="Optional old .dxf/.dwg file to preload")
    gui.add_argument("new", nargs="?", type=Path, help="Optional new .dxf/.dwg file to preload")

    return parser


def run_compare(args) -> int:
    if not args.old.exists():
        print(f"error: old file not found: {args.old}", file=sys.stderr)
        return 2
    if not args.new.exists():
        print(f"error: new file not found: {args.new}", file=sys.stderr)
        return 2

    def _progress(key, **kwargs):
        if not args.quiet:
            print(_PROGRESS_TEMPLATES[key].format(**kwargs))

    try:
        old_doc = load_document(args.old, on_progress=_progress)
        new_doc = load_document(args.new, on_progress=_progress)
    except UnsupportedFileFormat as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except (IOError, RuntimeError, ezdxf.DXFStructureError) as e:
        print(f"error: failed to read {args.old.name}/{args.new.name}: {e}", file=sys.stderr)
        return 2

    layers = _split_csv(args.layers)
    ignore_layers = _split_csv(args.ignore_layers)
    entity_types = _split_csv(args.types)
    ignore_entity_types = _split_csv(args.ignore_types)

    result = diff_documents(
        old_doc,
        new_doc,
        precision=args.precision,
        max_move_distance=args.max_move_distance,
        layers=layers,
        ignore_layers=ignore_layers,
        entity_types=entity_types,
        ignore_entity_types=ignore_entity_types,
        include_paperspace=args.include_paperspace,
        explode_blocks=args.explode_blocks,
        matching=args.matching,
        optimal_match_limit=args.optimal_match_limit,
    )

    warning_text = lopsided_warning_text(result)
    if warning_text:
        print(f"warning: {warning_text}", file=sys.stderr)
    for warning_text in oversized_groups_text(result):
        print(f"warning: {warning_text}", file=sys.stderr)
    for warning_text in unbounded_groups_text(result):
        print(f"warning: {warning_text}", file=sys.stderr)

    if not args.quiet:
        print(format_text_report(result, max_items=args.max_list))

    if args.output or args.png or args.svg:
        target_doc = build_diff_document(
            result,
            old_doc,
            new_doc,
            include_unchanged=not args.no_unchanged,
            overlay=args.overlay,
        )
        for audit_msg in getattr(target_doc, "dxfdiff_audit_errors", []):
            print(f"warning: unresolved DXF structure issue: {audit_msg}", file=sys.stderr)
        if args.output:
            from .render import with_hidden_layers

            hide_layer_categories = _split_csv(args.hide_layers)
            export_doc = with_hidden_layers(target_doc, hide_layer_categories)
            try:
                save_document(
                    export_doc, args.output, on_progress=_progress, version=args.dxf_version
                )
            except (UnsupportedFileFormat, RuntimeError) as e:
                print(f"error: {e}", file=sys.stderr)
                return 2
            if not args.quiet:
                print(f"\nDiff file written to {args.output}")

        if args.png or args.svg:
            from .render import status_layer_filter

            hidden = _split_csv(args.hide)
            filter_func = status_layer_filter(hidden) if hidden else None
            if args.png:
                render_to_file(
                    target_doc, args.png, dpi=args.dpi, bg=args.bg, filter_func=filter_func
                )
                if not args.quiet:
                    print(f"Diff image written to {args.png}")
            if args.svg:
                render_to_file(
                    target_doc, args.svg, dpi=args.dpi, bg=args.bg, filter_func=filter_func
                )
                if not args.quiet:
                    print(f"Diff image written to {args.svg}")

    if args.json:
        report = to_dict(result, str(args.old), str(args.new), args.precision)
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2))
        if not args.quiet:
            print(f"JSON report written to {args.json}")

    if args.fail_on_diff and not result.is_identical:
        return 1
    return 0


def run_gui(args) -> int:
    from .gui import launch

    launch(old_path=args.old, new_path=args.new)
    return 0


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)

    if not argv:
        # No arguments at all: launch the GUI for convenience (e.g. double-click).
        from .gui import launch

        launch()
        return 0

    # Allow the subcommand to be omitted: `dxfdiff old.dxf new.dxf`
    if argv[0] not in ("compare", "gui", "-h", "--help", "--version"):
        argv = ["compare"] + argv

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "gui":
        return run_gui(args)
    if args.command == "compare":
        return run_compare(args)

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
