import json

import ezdxf

from dxfdiff.cli import main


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
