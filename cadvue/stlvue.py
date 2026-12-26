"""
stlvue - a small desktop viewer for STL files (.stl), binary or ASCII

Run:
    stlvue                          opens every STL file in the current folder
    stlvue part.stl                 opens one or more files
    stlvue some_folder              opens every STL file in a folder
    stlvue part.stl --info          prints dimensions only, no window
    stlvue part.stl --file-unit m   the numbers in the file are metres

Also runs as "cadvue stlvue ..." and "python -m cadvue.stlvue ...".

If Qt does not work on this computer, a simpler window opens by itself;
"--simple" asks for that one directly.

Mouse:  left-drag rotate | middle-drag (or Shift+left) pan | wheel zoom
        left-click a face or edge to see its size

An STL file holds only triangles, without a unit. stlvue takes the unit from the
file header when it names one (as in "<stl unit=MM>"), and millimetres otherwise;
--file-unit overrides both. Neighbouring triangles that meet at less than the
feature angle (30 degrees) are joined into one face; the edges drawn are the
borders of those faces and the open edges of the mesh. Volume is reported only
for a closed mesh with consistent triangle orientation.
"""
import re
import struct
import sys
from dataclasses import dataclass
from functools import partial
from pathlib import Path

# _viewer loads Windows' own icuuc.dll first, so it must come before Qt.
from ._viewer import (UNITS, Part, describe, describe_pick, make_parser, num,  # noqa: F401
                      run, run_simple_window, run_window, xyz)
from . import _viewer

import numpy as np

STL_SUFFIXES = (".stl",)
FILE_FILTER = "STL files (*.stl *.STL)"
FEATURE_ANGLE = 30.0                  # degrees between neighbouring faces
PLANE_ANGLE = 0.5                     # degrees: a face flatter than this is a Plane
HEADER_UNITS = {"mm": "mm", "millimeter": "mm", "millimetre": "mm", "cm": "cm",
                "m": "m", "meter": "m", "metre": "m", "in": "inch", "inch": "inch"}
BINARY_TRIANGLE = np.dtype([("normal", "<f4", 3), ("vertices", "<f4", (3, 3)),
                            ("attribute", "<u2")])


@dataclass(kw_only=True)
class StlPart(Part):
    """One STL file. Faces are groups of triangles between feature edges."""
    binary: bool = True
    name: str = ""                    # the header text or ASCII solid name
    unit: str = "mm"                  # unit of the numbers in the file
    unit_source: str = "assumed"      # "file header", "--file-unit" or "assumed"
    n_triangles: int = 0
    n_vertices: int = 0
    n_shells: int = 0
    open_edges: int = 0               # edges with only one triangle
    bad_edges: int = 0                # edges with three or more triangles
    flipped: bool = False             # neighbours with opposite orientation

    @property
    def closed(self):
        return self.open_edges == 0 and self.bad_edges == 0

    def count_rows(self):
        kind = "binary" if self.binary else "ASCII"
        rows = [("Format", f"{kind} STL, {self.n_triangles:,} triangles, "
                           f"{self.n_vertices:,} vertices")]
        if self.name:
            rows.append(("Name", self.name))
        rows.append(("File unit", f"{self.unit} ({self.unit_source})"))
        rows.append(("Shells", str(self.n_shells)))
        if self.closed and not self.flipped:
            closed = "yes"
        else:
            problems = [f"{self.open_edges:,} open edges" if self.open_edges else "",
                        f"{self.bad_edges:,} edges shared by 3+ triangles"
                        if self.bad_edges else "",
                        "triangles facing opposite ways" if self.flipped else ""]
            closed = ("yes" if self.closed else "no") + ", " + ", ".join(p for p in problems if p)
        rows.append(("Closed", closed))
        return rows + super().count_rows()


# ---------------------------------------------------------------- reading
def read_stl(path):
    """Return (triangles as an (m, 3, 3) array, binary, header text) of an STL file."""
    data = Path(path).read_bytes()
    if len(data) >= 84:
        count = struct.unpack_from("<I", data, 80)[0]
        if len(data) == 84 + 50 * count:       # binary, even when it starts with "solid"
            tris = np.frombuffer(data, BINARY_TRIANGLE, count, 84)["vertices"]
            return tris.astype(float), True, _text(data[:80])
    if data.lstrip()[:5].lower() == b"solid":
        text = data.decode("latin-1")
        numbers = re.findall(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", text, re.IGNORECASE)
        if numbers and len(numbers) % 3 == 0:
            try:
                tris = np.array(numbers, float).reshape(-1, 3, 3)
            except ValueError:
                raise ValueError("an ASCII STL file with unreadable numbers") from None
            first = text.lstrip().splitlines()[0]
            return tris, False, _text(first[5:].encode("latin-1"))
        if not numbers and re.search(r"endsolid", text, re.IGNORECASE):
            raise ValueError("the file contains no triangles")
    raise ValueError("not a readable STL file")


def _text(raw):
    text = raw.split(b"\0")[0].decode("utf-8", errors="replace")
    return text.strip().strip('"').strip()


def header_unit(header):
    """The unit named in a header such as '<stl unit=MM>', or None."""
    found = re.search(r"\bunits?\s*[=:]\s*\"?([a-z]+)", header, re.IGNORECASE)
    return HEADER_UNITS.get(found.group(1).lower()) if found else None


def _groups(n, pairs):
    """Connected groups of n items joined by pairs: a label 0, 1, ... per item."""
    parent = np.arange(n)

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in pairs.tolist():
        ra, rb = root(a), root(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    roots = np.array([root(i) for i in range(n)], int)
    return np.unique(roots, return_inverse=True)[1].reshape(-1)


def _chains(segments):
    """Join (k, 2) vertex index segments into polylines (lists of vertex indices)."""
    neighbours = {}
    for a, b in segments.tolist():
        neighbours.setdefault(a, []).append(b)
        neighbours.setdefault(b, []).append(a)
    used, lines = set(), []

    def walk(start, nxt):
        line = [start]
        prev, cur = start, nxt
        used.add((min(prev, cur), max(prev, cur)))
        while True:
            line.append(cur)
            if len(neighbours[cur]) != 2:
                return line
            step = next((v for v in neighbours[cur]
                         if (min(cur, v), max(cur, v)) not in used), None)
            if step is None:                   # back at the start of a loop
                return line
            used.add((min(cur, step), max(cur, step)))
            prev, cur = cur, step

    # open chains start at ends and junctions; what remains are closed loops
    for start in [v for v, n in neighbours.items() if len(n) != 2] + list(neighbours):
        for nxt in neighbours[start]:
            if (min(start, nxt), max(start, nxt)) not in used:
                lines.append(walk(start, nxt))
    return lines


def _edge_info(line):
    """Type, length, ends and (for a round loop) radius of a polyline in mm."""
    length = float(np.linalg.norm(np.diff(line, axis=0), axis=1).sum())
    info = dict(type="Polyline", length=length, start=line[0], end=line[-1], radius=None)
    span = line[-1] - line[0]
    if len(line) == 2 or (np.linalg.norm(span) > 0 and np.allclose(
            np.linalg.norm(span), length, rtol=1e-6)):
        info["type"] = "Line"
    elif np.allclose(line[0], line[-1]) and len(line) > 7:
        points = line[:-1]
        reach = np.linalg.norm(points - points.mean(axis=0), axis=1)
        # root-mean-square distance from the best-fitting plane
        flat = np.linalg.svd(points - points.mean(axis=0), compute_uv=False)[-1]
        flat /= np.sqrt(len(points))
        if reach.std() < 0.01 * reach.mean() and flat < 0.01 * reach.mean():
            info.update(type="Circle", radius=float(reach.mean()))
        else:
            info["type"] = "Closed polyline"
    return info


def load_stl(path, file_unit="auto"):
    """Read an STL file into an StlPart, in mm. Raises ValueError if it cannot be read.

    file_unit is the unit of the numbers in the file: "auto" takes it from the
    header and assumes mm when the header names none.
    """
    path = Path(path)
    tris, binary, name = read_stl(path)
    if file_unit == "auto":
        unit = header_unit(name)
        source = "file header" if unit else "assumed"
        unit = unit or "mm"
    else:
        unit, source = file_unit, "--file-unit"
    name = re.sub(r"\s*<stl[^>]*>", "", name).strip()

    tris = tris * UNITS[unit]
    if not np.isfinite(tris).all():
        raise ValueError("the file contains invalid numbers")
    normal = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    double_area = np.linalg.norm(normal, axis=1)
    real = double_area > 0                                 # drop zero-area triangles
    tris, normal, double_area = tris[real], normal[real], double_area[real]
    if not len(tris):
        raise ValueError("the file contains no triangles")
    normal /= double_area[:, None]
    m = len(tris)

    # Weld corners that have the same coordinates.
    points, corners = np.unique(tris.reshape(-1, 3), axis=0, return_inverse=True)
    corners = corners.reshape(m, 3)
    lo, hi = points.min(axis=0), points.max(axis=0)

    # Every triangle side; sides of neighbouring triangles have the same key.
    ends = corners[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    low, high = ends.min(axis=1), ends.max(axis=1)
    key = low * len(points) + high
    owner = np.repeat(np.arange(m), 3)
    order = np.argsort(key, kind="stable")
    key, owner, forward = key[order], owner[order], (ends[:, 0] < ends[:, 1])[order]
    _, first, uses = np.unique(key, return_index=True, return_counts=True)
    shared = np.flatnonzero(key[1:] == key[:-1])          # side i and i + 1 match
    pairs = np.column_stack([owner[shared], owner[shared + 1]])
    manifold = uses[np.searchsorted(key[first], key[shared])] == 2
    # two triangles that run along their common side the same way face opposite ways
    flipped = bool(np.any((forward[shared] == forward[shared + 1])[manifold]))

    shells = _groups(m, pairs)
    smooth = manifold & ((normal[pairs[:, 0]] * normal[pairs[:, 1]]).sum(axis=1)
                         > np.cos(np.radians(FEATURE_ANGLE)))
    faces = _groups(m, pairs[smooth])

    # Edges: sides on the border of a face, or with other than two triangles.
    sides = np.column_stack([low[order], high[order]])
    border = np.ones(len(key), bool)
    border[shared[smooth]] = border[shared[smooth] + 1] = False
    keep = np.zeros(len(key), bool)
    keep[first] = True                                    # one copy of each side
    edge_lines = [points[line] for line in _chains(sides[keep & border])]
    edges_info = [_edge_info(line) for line in edge_lines]

    # Faces: area, centroid, extent and whether they are flat.
    area = double_area / 2
    n_faces = faces.max() + 1
    face_area = np.bincount(faces, area, n_faces)
    centre = np.column_stack([np.bincount(faces, area * tris[:, :, k].mean(axis=1), n_faces)
                              for k in range(3)]) / face_area[:, None]
    flo = np.full((n_faces, 3), np.inf)
    fhi = np.full((n_faces, 3), -np.inf)
    np.minimum.at(flo, faces, tris.min(axis=1))
    np.maximum.at(fhi, faces, tris.max(axis=1))
    mean_normal = np.column_stack([np.bincount(faces, area * normal[:, k], n_faces)
                                   for k in range(3)])
    mean_normal /= np.maximum(np.linalg.norm(mean_normal, axis=1), 1e-300)[:, None]
    worst = np.ones(n_faces)
    np.minimum.at(worst, faces, (normal * mean_normal[faces]).sum(axis=1))
    plane = worst > np.cos(np.radians(PLANE_ANGLE))
    faces_info = [dict(type="Plane" if plane[i] else "Curved", area=float(face_area[i]),
                       centre=centre[i], size=fhi[i] - flo[i], radius=None)
                  for i in range(n_faces)]

    # Display mesh: corners are shared within a face only, for crisp shading.
    display, corners = np.unique(np.column_stack([np.repeat(faces, 3), corners.reshape(-1)]),
                                 axis=0, return_inverse=True)
    corners = corners.reshape(m, 3)

    open_edges, bad_edges = int(np.sum(uses == 1)), int(np.sum(uses > 2))
    volume = None
    if open_edges == 0 and bad_edges == 0 and not flipped:
        volume = abs(float(np.einsum("ij,ij->i", tris[:, 0],
                                     np.cross(tris[:, 1], tris[:, 2])).sum()) / 6)
    return StlPart(path=path, points=points[display[:, 1]], triangles=corners,
                   face_ids=faces, edges=edge_lines, faces_info=faces_info,
                   edges_info=edges_info, lo=lo, hi=hi, volume=volume,
                   area=float(area.sum()), binary=binary, name=name, unit=unit,
                   unit_source=source, n_triangles=m, n_vertices=len(points),
                   n_shells=int(shells.max() + 1), open_edges=open_edges,
                   bad_edges=bad_edges, flipped=flipped)


def collect_files(arguments):
    """STL files named in arguments or found in the folders named there."""
    return _viewer.collect_files(arguments, STL_SUFFIXES)


def main(argv=None, prog=None):
    parser = make_parser(prog or "stlvue", "View STL (.stl) files.")
    parser.add_argument("--file-unit", choices=["auto", *UNITS], default="auto",
                        help="unit of the numbers in the files (default: from the "
                             "file header, else mm)")
    args = parser.parse_args(argv)
    load = partial(load_stl, file_unit=args.file_unit)
    return run(args, load, STL_SUFFIXES, "stlvue", FILE_FILTER)


if __name__ == "__main__":
    sys.exit(main())
