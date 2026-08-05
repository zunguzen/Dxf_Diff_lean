import json

import ezdxf

from dxfdiff.cli import main
from dxfdiff.render import status_layer_filter


def _write_fixtures(tmp_path):
    old = ezdxf.new("R2010")
    old.modelspace().add_line((0, 0), (10, 0))
    old.modelspace().add_circle((5, 5), 2)
    old_path = tmp_path / "old.dxf"
    old.saveas(old_path)

    new = ezdxf.new("R2010")
    new.modelspace().add_line((0, 0), (10, 0))
    new.modelspace().add_circle((5, 5), 3)
    new.modelspace().add_line((20, 20), (30, 30))
    new_path = tmp_path / "new.dxf"
    new.saveas(new_path)

    return old_path, new_path


def test_cli_compare_writes_outputs(tmp_path, capsys):
    old_path, new_path = _write_fixtures(tmp_path)
    out_dxf = tmp_path / "diff.dxf"
    out_png = tmp_path / "diff.png"
    out_json = tmp_path / "report.json"

    exit_code = main(
        [
            "compare",
            str(old_path),
            str(new_path),
            "-o",
            str(out_dxf),
            "--png",
            str(out_png),
            "--json",
            str(out_json),
        ]
    )

    assert exit_code == 0
    assert out_dxf.exists()
    assert out_png.exists()
    assert out_json.exists()

    report = json.loads(out_json.read_text())
    assert report["summary"]["added"] == 1
    assert report["summary"]["modified"] == 1

    captured = capsys.readouterr()
    assert "DXF diff summary" in captured.out


def test_cli_hide_layers_turns_off_layer_in_output_but_not_png(tmp_path):
    import numpy as np
    from PIL import Image

    old_path, new_path = _write_fixtures(tmp_path)

    def _run(hide_layers_flag):
        out_dxf = tmp_path / f"diff_{hide_layers_flag}.dxf"
        out_png = tmp_path / f"diff_{hide_layers_flag}.png"
        args = [
            "compare",
            str(old_path),
            str(new_path),
            "-o",
            str(out_dxf),
            "--png",
            str(out_png),
            "-q",
        ]
        if hide_layers_flag:
            args += ["--hide-layers", "added"]
        assert main(args) == 0
        return out_dxf, out_png

    plain_dxf, plain_png = _run(False)
    hidden_dxf, hidden_png = _run(True)

    assert not ezdxf.readfile(plain_dxf).layers.get("DIFF_ADDED").is_off()
    assert ezdxf.readfile(hidden_dxf).layers.get("DIFF_ADDED").is_off()

    # --hide-layers must not leak into the PNG - it only affects the
    # exported DXF/DWG file, images are independently controlled by --hide
    def _non_white(path):
        return (np.array(Image.open(path).convert("L")) < 250).sum()

    assert _non_white(plain_png) == _non_white(hidden_png)


def test_cli_shorthand_without_subcommand(tmp_path):
    old_path, new_path = _write_fixtures(tmp_path)
    exit_code = main([str(old_path), str(new_path), "-q"])
    assert exit_code == 0


def test_cli_fail_on_diff(tmp_path):
    old_path, new_path = _write_fixtures(tmp_path)
    assert main(["compare", str(old_path), str(old_path), "--fail-on-diff", "-q"]) == 0
    assert main(["compare", str(old_path), str(new_path), "--fail-on-diff", "-q"]) == 1


def test_cli_missing_file_exits_nonzero(tmp_path):
    exit_code = main(["compare", str(tmp_path / "missing.dxf"), str(tmp_path / "missing2.dxf"), "-q"])
    assert exit_code == 2


def test_cli_explode_blocks_reveals_change_hidden_in_block(tmp_path):
    old = ezdxf.new("R2010")
    blk = old.blocks.new("ROOM")
    blk.add_circle((2, 2), 1, dxfattribs={"layer": "FIXTURES"})
    old.modelspace().add_blockref("ROOM", (0, 0))
    old_path = tmp_path / "old.dxf"
    old.saveas(old_path)

    new = ezdxf.new("R2010")
    blk2 = new.blocks.new("ROOM")
    blk2.add_circle((2, 2), 1.5, dxfattribs={"layer": "FIXTURES"})
    new.modelspace().add_blockref("ROOM", (0, 0))
    new_path = tmp_path / "new.dxf"
    new.saveas(new_path)

    atomic_json = tmp_path / "atomic.json"
    main(["compare", str(old_path), str(new_path), "-q", "--json", str(atomic_json)])
    assert json.loads(atomic_json.read_text())["summary"] == {
        "unchanged": 1,
        "removed": 0,
        "added": 0,
        "modified": 0,
    }

    exploded_json = tmp_path / "exploded.json"
    main(
        [
            "compare",
            str(old_path),
            str(new_path),
            "--explode-blocks",
            "-q",
            "--json",
            str(exploded_json),
        ]
    )
    assert json.loads(exploded_json.read_text())["summary"] == {
        "unchanged": 0,
        "removed": 0,
        "added": 0,
        "modified": 1,
    }


def test_cli_overlay_preserves_new_file_structure(tmp_path):
    old_path, new_path = _write_fixtures(tmp_path)

    default_out = tmp_path / "default.dxf"
    main(["compare", str(old_path), str(new_path), "-o", str(default_out), "-q"])
    default_doc = ezdxf.readfile(str(default_out))
    default_entity_count = len(default_doc.modelspace())

    overlay_out = tmp_path / "overlay.dxf"
    exit_code = main(
        ["compare", str(old_path), str(new_path), "-o", str(overlay_out), "--overlay", "-q"]
    )

    assert exit_code == 0
    overlay_doc = ezdxf.readfile(str(overlay_out))
    # overlay mode has every native new-file entity (3) plus highlighted
    # duplicates for added/modified_new (2), versus the minimal default
    # output which only ever contains one copy of each classified entity
    assert len(overlay_doc.modelspace()) > default_entity_count

    f = status_layer_filter({"removed", "added", "modified_old", "modified_new", "unchanged"})
    visible_types = sorted(e.dxftype() for e in overlay_doc.modelspace() if f(e))
    assert visible_types == ["CIRCLE", "LINE", "LINE"]  # exactly new.dxf's own 3 entities


def test_cli_dxf_version_flag_controls_output_version(tmp_path):
    old_path, new_path = _write_fixtures(tmp_path)
    out = tmp_path / "diff.dxf"

    exit_code = main(
        ["compare", str(old_path), str(new_path), "-o", str(out), "--dxf-version", "R2013", "-q"]
    )

    assert exit_code == 0
    assert ezdxf.readfile(str(out)).dxfversion == "AC1027"
