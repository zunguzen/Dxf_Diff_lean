import ezdxf
import pytest

from dxfdiff_lean.io_utils import (
    DEFAULT_DWG_VERSION,
    SUPPORTED_DXF_VERSIONS,
    UnsupportedFileFormat,
    is_dwg,
    load_document,
    odafc_available,
    save_document,
)


def test_is_dwg():
    assert is_dwg("plan.DWG") is True
    assert is_dwg("plan.dxf") is False


def test_odafc_available_returns_bool():
    assert isinstance(odafc_available(), bool)


def test_load_document_reads_dxf(tmp_path):
    doc = ezdxf.new("R2010")
    doc.modelspace().add_line((0, 0), (1, 1))
    path = tmp_path / "sample.dxf"
    doc.saveas(path)

    loaded = load_document(path)

    assert loaded.modelspace().query("LINE")


def test_load_document_reports_progress(tmp_path):
    doc = ezdxf.new("R2010")
    path = tmp_path / "sample.dxf"
    doc.saveas(path)

    calls = []
    load_document(path, on_progress=lambda key, **kw: calls.append((key, kw)))

    assert calls == [("read_dxf", {"name": "sample.dxf"})]


def test_load_document_rejects_unsupported_extension(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("not a drawing")

    with pytest.raises(UnsupportedFileFormat):
        load_document(path)


def test_load_document_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_document(tmp_path / "missing.dxf")


def test_save_document_writes_dxf(tmp_path):
    doc = ezdxf.new("R2010")
    doc.modelspace().add_line((0, 0), (1, 1))
    out = tmp_path / "out.dxf"

    save_document(doc, out)

    assert out.exists()
    reloaded = ezdxf.readfile(str(out))
    assert reloaded.modelspace().query("LINE")


def test_save_document_rejects_unsupported_extension(tmp_path):
    doc = ezdxf.new("R2010")
    with pytest.raises(UnsupportedFileFormat):
        save_document(doc, tmp_path / "out.bad")


def test_save_document_defaults_to_the_documents_own_version(tmp_path):
    doc = ezdxf.new("R2018")
    doc.modelspace().add_line((0, 0), (1, 1))
    out = tmp_path / "out.dxf"

    save_document(doc, out)

    assert ezdxf.readfile(str(out)).dxfversion == "AC1032"


def test_save_document_version_override_writes_requested_version(tmp_path):
    doc = ezdxf.new("R2018")
    doc.modelspace().add_line((0, 0), (1, 1))
    out = tmp_path / "out.dxf"

    save_document(doc, out, version="R2013")

    assert ezdxf.readfile(str(out)).dxfversion == "AC1027"


def test_supported_dxf_versions_are_all_valid_ezdxf_versions():
    for version in SUPPORTED_DXF_VERSIONS:
        doc = ezdxf.new(version)  # raises DXFVersionError if not a real, supported version
        assert doc is not None


@pytest.mark.skipif(odafc_available(), reason="only exercises the not-installed error path")
def test_load_document_dwg_without_odafc_raises_runtime_error(tmp_path):
    # An existing-but-bogus .dwg is enough to reach the ODA File Converter
    # invocation itself (rather than a plain file-not-found) and exercise
    # our error translation to RuntimeError with the install hint.
    path = tmp_path / "sample.dwg"
    path.write_bytes(b"not a real dwg")

    with pytest.raises(RuntimeError):
        load_document(path)


def test_load_document_pins_same_dwg_version_for_both_files(tmp_path, monkeypatch):
    # old.dwg and new.dwg must convert to the *same* DXF version even if
    # ODA File Converter would auto-detect different native versions for
    # each - otherwise version-specific representation differences can
    # masquerade as huge geometric diffs between old and new.
    import dxfdiff_lean.io_utils as io_utils

    calls = []

    def fake_readfile(filename, version=None, *, audit=False):
        calls.append((filename, version, audit))
        return ezdxf.new("R2010")

    monkeypatch.setattr("ezdxf.addons.odafc.readfile", fake_readfile)

    old = tmp_path / "old.dwg"
    new = tmp_path / "new.dwg"
    old.write_bytes(b"fake")
    new.write_bytes(b"fake")

    load_document(old)
    load_document(new)

    assert len(calls) == 2
    versions = {c[1] for c in calls}
    audits = {c[2] for c in calls}
    assert versions == {DEFAULT_DWG_VERSION}
    assert audits == {True}
