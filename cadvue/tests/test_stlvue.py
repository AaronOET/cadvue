import struct
from pathlib import Path

import numpy as np
import pytest

from cadvue import cli, stlvue

# The sample STL files of the repository; not shipped in the package.
SAMPLES = Path(__file__).resolve().parents[2] / "prototype" / "STL"

# A 10 x 20 x 30 box: 8 corners, 12 triangles facing outwards.
CORNERS = np.array([[x, y, z] for x in (0, 10) for y in (0, 20) for z in (0, 30)], float)
BOX = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
       (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]


def write_binary(path, triangles, header=b"test box", corners=CORNERS):
    with open(path, "wb") as f:
        f.write(header.ljust(80, b"\0"))
        f.write(struct.pack("<I", len(triangles)))
        for tri in triangles:
            f.write(struct.pack("<12fH", 0, 0, 0, *corners[list(tri)].ravel(), 0))
    return path


def write_ascii(path, triangles, name="box"):
    lines = [f"solid {name}"]
    for tri in triangles:
        lines += ["  facet normal 0 0 0", "    outer loop"]
        lines += [f"      vertex {x:e} {y:e} {z:e}" for x, y, z in CORNERS[list(tri)]]
        lines += ["    endloop", "  endfacet"]
    path.write_text("\n".join(lines + [f"endsolid {name}", ""]))
    return path


@pytest.fixture(params=["binary", "ascii"])
def box(request, tmp_path):
    if request.param == "binary":
        return write_binary(tmp_path / "box.stl", BOX)
    return write_ascii(tmp_path / "box.stl", BOX)


def test_cli_lists_stlvue(capsys):
    assert cli.main([]) == 0
    assert "stlvue" in capsys.readouterr().out


def test_stlvue_help(capsys):
    with pytest.raises(SystemExit) as stop:
        stlvue.main(["-h"])
    assert stop.value.code == 0
    out = capsys.readouterr().out
    assert "usage: stlvue" in out and "--file-unit" in out


def test_box(box):
    part = stlvue.load_stl(box)
    assert part.size == pytest.approx([10, 20, 30])
    assert part.area == pytest.approx(2 * (10 * 20 + 20 * 30 + 10 * 30))
    assert part.volume == pytest.approx(6000)
    assert (part.n_triangles, part.n_vertices, part.n_shells) == (12, 8, 1)
    assert part.closed and not part.flipped
    assert len(part.faces_info) == 6 and {f["type"] for f in part.faces_info} == {"Plane"}
    assert sorted(e["length"] for e in part.edges_info) == [10] * 4 + [20] * 4 + [30] * 4
    assert {e["type"] for e in part.edges_info} == {"Line"}
    assert part.unit_source == "assumed"


def test_box_face_pick(box):
    part = stlvue.load_stl(box)
    top = max(range(6), key=lambda i: part.faces_info[i]["centre"][2])
    rows = dict(stlvue.describe_pick(part, "face", top))
    assert rows["Area"] == "200 mm²"
    assert rows["Centroid"] == "(5, 10, 30) mm"


def test_display_mesh_keeps_faces_apart(box):
    part = stlvue.load_stl(box)
    assert len(part.points) == 24             # 4 corners for each of the 6 faces
    assert len(part.triangles) == len(part.face_ids) == 12


def test_open_box_has_no_volume(tmp_path):
    part = stlvue.load_stl(write_binary(tmp_path / "open.stl", BOX[:-2]))
    assert not part.closed and part.open_edges == 4 and part.volume is None
    assert dict(part.count_rows())["Closed"] == "no, 4 open edges"
    assert [e["type"] for e in part.edges_info].count("Closed polyline") <= 1


def test_flipped_triangle(tmp_path):
    triangles = BOX[:-1] + [BOX[-1][::-1]]
    part = stlvue.load_stl(write_binary(tmp_path / "flipped.stl", triangles))
    assert part.closed and part.flipped and part.volume is None


def test_two_shells(tmp_path):
    corners = np.vstack([CORNERS, CORNERS + [50, 0, 0]])
    triangles = BOX + [tuple(i + 8 for i in tri) for tri in BOX]
    part = stlvue.load_stl(write_binary(tmp_path / "two.stl", triangles, corners=corners))
    assert part.n_shells == 2 and part.closed and part.volume == pytest.approx(12000)
    assert part.size == pytest.approx([60, 20, 30])


def test_shared_side_of_three_triangles(tmp_path):
    triangles = BOX + [(0, 1, 7)]       # a fin on side 0-1 and diagonal 1-7, open at 7-0
    part = stlvue.load_stl(write_binary(tmp_path / "fin.stl", triangles))
    assert (part.bad_edges, part.open_edges) == (2, 1)
    assert not part.closed and part.volume is None


def test_header_unit(tmp_path):
    part = stlvue.load_stl(write_binary(tmp_path / "m.stl", BOX, b'"box<stl unit=M>"'))
    assert part.size == pytest.approx([10000, 20000, 30000])
    assert (part.unit, part.unit_source, part.name) == ("m", "file header", "box")


def test_file_unit_overrides_header(tmp_path):
    path = write_binary(tmp_path / "m.stl", BOX, b'"box<stl unit=M>"')
    part = stlvue.load_stl(path, file_unit="inch")
    assert part.size == pytest.approx([254, 508, 762])
    assert part.unit_source == "--file-unit"


@pytest.mark.parametrize("header, unit", [("<stl unit=MM>", "mm"), ("units: inch", "inch"),
                                          ("UNIT=CM", "cm"), ("OpenSCAD Model", None)])
def test_header_unit_names(header, unit):
    assert stlvue.header_unit(header) == unit


def test_binary_file_starting_with_solid(tmp_path):
    part = stlvue.load_stl(write_binary(tmp_path / "s.stl", BOX, b"solid exported"))
    assert part.binary and part.volume == pytest.approx(6000)


@pytest.mark.parametrize("content", [b"", b"hello", b"solid x\nendsolid x\n"])
def test_rejects_other_files(tmp_path, content):
    path = tmp_path / "bad.stl"
    path.write_bytes(content)
    with pytest.raises(ValueError):
        stlvue.load_stl(path)


def test_chains_loop_and_branch():
    lines = stlvue._chains(np.array([[0, 1], [1, 2], [2, 0], [2, 3]]))
    assert sorted(len(line) for line in lines) == [2, 4]


def test_circle_edge():
    angle = np.linspace(0, 2 * np.pi, 33)
    ring = np.column_stack([5 * np.cos(angle), 5 * np.sin(angle), np.zeros(33)])
    ring[-1] = ring[0]
    info = stlvue._edge_info(ring)
    assert info["type"] == "Circle" and info["radius"] == pytest.approx(5, rel=1e-3)


def test_info(box, capsys):
    assert stlvue.main([str(box), "--info", "--unit", "cm"]) == 0
    out = capsys.readouterr().out
    assert "Volume      6 cm³" in out and "Closed      yes" in out


def test_info_through_cadvue(box, capsys):
    assert cli.main(["stlvue", str(box.parent), "--info"]) == 0
    assert capsys.readouterr().out.count("File        ") == 1


def test_info_without_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert stlvue.main(["--info"]) == 1


# ---------------------------------------------------------------- sample files
SAMPLE_FILES = {
    # name: (size in mm, triangles, unit, unit source)
    "Round Plate 1x1.stl": ([7.8, 7.8, 4.8], 4870, "mm", "assumed"),
    "Round Plate 1x1_002.stl": ([198.12, 198.12, 121.92], 4254, "mm", "file header"),
    "Tripod Block.stl": ([2841.67, 2303.84, 2601.33], 70926, "m", "file header"),
    "export.stl": ([15.8, 15.8, 11.2], 13884, "mm", "assumed"),
    "export2.stl": ([198.12, 198.12, 121.92], 3228, "mm", "file header"),
}


@pytest.mark.skipif(not SAMPLES.is_dir(), reason="prototype/STL is not in this checkout")
@pytest.mark.parametrize("name", SAMPLE_FILES)
def test_sample_file(name):
    size, triangles, unit, source = SAMPLE_FILES[name]
    part = stlvue.load_stl(SAMPLES / name)
    assert part.size == pytest.approx(size, abs=0.01)
    assert part.binary and part.n_triangles == triangles
    assert (part.unit, part.unit_source) == (unit, source)
    assert part.closed and part.n_shells == 1 and part.volume > 0
    assert part.face_ids.max() + 1 == len(part.faces_info)


@pytest.mark.skipif(not SAMPLES.is_dir(), reason="prototype/STL is not in this checkout")
def test_sample_plate_volume_and_studs():
    part = stlvue.load_stl(SAMPLES / "Round Plate 1x1.stl")
    assert part.volume == pytest.approx(111.44, abs=0.01)
    radii = [e["radius"] for e in part.edges_info if e["type"] == "Circle"]
    assert any(r == pytest.approx(2.5, abs=0.01) for r in radii)   # the 5 mm stud


@pytest.mark.skipif(not SAMPLES.is_dir(), reason="prototype/STL is not in this checkout")
def test_sample_folder_info(capsys):
    assert stlvue.main([str(SAMPLES), "--info"]) == 0
    assert capsys.readouterr().out.count("File        ") == len(SAMPLE_FILES)
