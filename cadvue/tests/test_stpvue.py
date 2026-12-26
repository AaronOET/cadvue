from pathlib import Path

import pytest

from cadvue import cli

DATA = Path(__file__).parent / "data"

stpvue = pytest.importorskip("cadvue.stpvue")       # needs cadquery-ocp


def test_cli_lists_tools(capsys):
    assert cli.main([]) == 0
    assert "stpvue" in capsys.readouterr().out


@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_cli_help(flag, capsys):
    assert cli.main([flag]) == 0
    out = capsys.readouterr().out
    assert "--help" in out and "--version" in out


@pytest.mark.parametrize("flag", ["-v", "--version"])
def test_cli_version(flag, capsys):
    assert cli.main([flag]) == 0
    assert capsys.readouterr().out.startswith("cadvue ")


@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_stpvue_help(flag, capsys):
    with pytest.raises(SystemExit) as stop:
        stpvue.main([flag])
    assert stop.value.code == 0
    assert "usage: stpvue" in capsys.readouterr().out


def test_cli_unknown_tool(capsys):
    assert cli.main(["nosuchtool"]) == 2


def test_num():
    assert stpvue.num(10000) == "10,000"
    assert stpvue.num(1e-12) == "0"
    assert stpvue.num(2.5e7) == "25,000,000"


def test_collect_files_from_folder():
    names = [p.name for p in stpvue.collect_files([DATA])]
    assert names == ["pipe_A.stp", "pipe_B.stp", "pipe_C.stp"]


@pytest.mark.parametrize("name, width", [("pipe_A.stp", 20), ("pipe_B.stp", 40),
                                         ("pipe_C.stp", 200)])
def test_load_step(name, width):
    part = stpvue.load_step(DATA / name)
    assert part.size == pytest.approx([10000, width, 0], abs=1e-6)
    assert part.area == pytest.approx(10000 * width)
    assert (part.n_solids, len(part.faces_info), len(part.edges_info)) == (0, 1, 4)
    assert part.volume is None
    assert len(part.triangles) and part.face_ids.max() == 0


def test_describe_in_metres():
    rows = dict(stpvue.describe(stpvue.load_step(DATA / "pipe_C.stp"), "m"))
    assert rows["X size"].startswith("10 m")
    assert rows["Total area"] == "2 m²"


def test_describe_pick_edge():
    part = stpvue.load_step(DATA / "pipe_A.stp")
    rows = dict(stpvue.describe_pick(part, "edge", 0))
    assert rows["Selected"] == "edge 1 (Line)"
    assert rows["Length"] in ("10,000 mm", "20 mm")


def test_load_step_rejects_other_files(tmp_path):
    bad = tmp_path / "bad.stp"
    bad.write_text("not a STEP file")
    with pytest.raises(ValueError):
        stpvue.load_step(bad)


def test_info(capsys):
    assert stpvue.main([str(DATA / "pipe_B.stp"), "--info"]) == 0
    out = capsys.readouterr().out
    assert "pipe_B.stp" in out and "40 mm" in out


def test_info_through_cadvue(capsys):
    assert cli.main(["stpvue", str(DATA), "--info", "--unit", "cm"]) == 0
    assert capsys.readouterr().out.count("File ") == 3


def test_info_without_files(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert stpvue.main(["--info"]) == 1
