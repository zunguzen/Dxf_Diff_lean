"""Generate a small pair of sample DXF drawings to try dxfdiff-lean on.

Usage:
    python examples/generate_samples.py
    dxfdiff-lean examples/room_old.dxf examples/room_new.dxf --png examples/room_diff.png
"""

from pathlib import Path

import ezdxf

HERE = Path(__file__).parent


def make_old():
    doc = ezdxf.new("R2010", setup=True)
    msp = doc.modelspace()
    doc.layers.add("WALLS", color=7)
    doc.layers.add("DOORS", color=5)
    doc.layers.add("ANNOTATION", color=2)

    # room outline
    msp.add_lwpolyline(
        [(0, 0), (0, 5000), (4000, 5000), (4000, 0)],
        close=True,
        dxfattribs={"layer": "WALLS"},
    )
    # a door opening
    msp.add_circle((2000, 0), 900, dxfattribs={"layer": "DOORS"})
    # a window that will be removed in the new revision
    msp.add_line((0, 2000), (0, 3000), dxfattribs={"layer": "WALLS"})
    # room label
    msp.add_text("Office 101", dxfattribs={"insert": (1500, 2500), "layer": "ANNOTATION", "height": 200})

    return doc


def make_new():
    doc = ezdxf.new("R2010", setup=True)
    msp = doc.modelspace()
    doc.layers.add("WALLS", color=7)
    doc.layers.add("DOORS", color=5)
    doc.layers.add("ANNOTATION", color=2)

    # same room outline (unchanged)
    msp.add_lwpolyline(
        [(0, 0), (0, 5000), (4000, 5000), (4000, 0)],
        close=True,
        dxfattribs={"layer": "WALLS"},
    )
    # door moved and enlarged (modified)
    msp.add_circle((2200, 0), 1000, dxfattribs={"layer": "DOORS"})
    # window removed (no matching line in new file)
    # new partition wall added
    msp.add_line((2000, 0), (2000, 5000), dxfattribs={"layer": "WALLS"})
    # label text changed (modified)
    msp.add_text("Office 101A", dxfattribs={"insert": (1500, 2500), "layer": "ANNOTATION", "height": 200})

    return doc


if __name__ == "__main__":
    make_old().saveas(HERE / "room_old.dxf")
    make_new().saveas(HERE / "room_new.dxf")
    print(f"Wrote {HERE / 'room_old.dxf'} and {HERE / 'room_new.dxf'}")
