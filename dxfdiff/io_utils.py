"""File loading helpers: transparently read both .dxf and .dwg files.

.dwg support is provided by ezdxf's `odafc` addon, which shells out to
the free ODA File Converter to convert the file to DXF on the fly.
"""

from __future__ import annotations

from pathlib import Path

import ezdxf
from ezdxf.document import Drawing

ODA_DOWNLOAD_HINT = (
    "DWG support requires the free 'ODA File Converter' to be installed and "
    "on your PATH (or in its default install location).\n"
    "Download: https://www.opendesign.com/guestfiles/oda_file_converter\n"
    "Details: https://ezdxf.readthedocs.io/en/stable/addons/odafc.html"
)

SUPPORTED_EXTENSIONS = (".dxf", ".dwg")

# ODA File Converter defaults to converting each DWG to *its own*
# detected source version. For a diff, old/new must land on the same
# DXF version - otherwise version-specific representation differences
# (entity support, precision, ...) between two independently-detected
# versions can masquerade as huge geometric diffs. Pin both to a single,
# modern, widely-supported version instead.
DEFAULT_DWG_VERSION = "R2018"


class UnsupportedFileFormat(ValueError):
    pass


def is_dwg(path) -> bool:
    return Path(path).suffix.lower() == ".dwg"


def odafc_available() -> bool:
    """Whether the ODA File Converter executable can be found."""
    try:
        from ezdxf.addons import odafc
    except ImportError:
        return False
    return odafc.is_installed()


def load_document(path, on_progress=None, dwg_version=DEFAULT_DWG_VERSION) -> Drawing:
    """Read a .dxf or .dwg file into an ezdxf Drawing.

    on_progress, if given, is called as on_progress(stage_key, name=...)
    before the potentially slow steps, where stage_key is one of
    "read_dxf"/"read_dwg". Callers (CLI/GUI) own the actual wording so
    each can present it in its own language.

    dwg_version pins the DXF version a .dwg is converted to (see
    DEFAULT_DWG_VERSION); pass the same value for both files in a
    comparison (the default already does this). audit=True is passed
    to the ODA File Converter to repair structural issues during
    conversion instead of silently dropping/losing content.
    """
    path = Path(path)
    suffix = path.suffix.lower()

    if suffix == ".dxf":
        if on_progress:
            on_progress("read_dxf", name=path.name)
        return ezdxf.readfile(str(path))

    if suffix == ".dwg":
        from ezdxf.addons import odafc

        if on_progress:
            on_progress("read_dwg", name=path.name)
        try:
            return odafc.readfile(str(path), version=dwg_version, audit=True)
        except odafc.ODAFCNotInstalledError as exc:
            raise RuntimeError(ODA_DOWNLOAD_HINT) from exc
        except odafc.ODAFCError as exc:
            raise RuntimeError(f"Failed to convert {path.name}: {exc}") from exc

    raise UnsupportedFileFormat(
        f"Unsupported file type '{path.suffix}' for {path.name} "
        f"(expected one of {', '.join(SUPPORTED_EXTENSIONS)})"
    )


def save_document(doc: Drawing, path, on_progress=None) -> None:
    """Write a Drawing to a .dxf or .dwg file (the latter via the ODA
    File Converter, converting a temporary DXF).

    on_progress, if given, is called as on_progress(stage_key, name=...)
    with stage_key one of "write_dxf"/"write_dwg".
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    suffix = path.suffix.lower()

    if suffix == ".dxf":
        if on_progress:
            on_progress("write_dxf", name=path.name)
        doc.saveas(str(path))
        return

    if suffix == ".dwg":
        from ezdxf.addons import odafc

        if on_progress:
            on_progress("write_dwg", name=path.name)
        try:
            odafc.export_dwg(doc, str(path), version=DEFAULT_DWG_VERSION, audit=True, replace=True)
        except odafc.ODAFCNotInstalledError as exc:
            raise RuntimeError(ODA_DOWNLOAD_HINT) from exc
        except odafc.ODAFCError as exc:
            raise RuntimeError(f"Failed to write {path.name}: {exc}") from exc
        return

    raise UnsupportedFileFormat(
        f"Unsupported file type '{path.suffix}' for {path.name} "
        f"(expected one of {', '.join(SUPPORTED_EXTENSIONS)})"
    )
