"""
stpvue - a small desktop viewer for STEP files (.stp / .step)

Run:
    stpvue                          opens every STEP file in the current folder
    stpvue pipe_A.stp               opens one or more files
    stpvue some_folder              opens every STEP file in a folder
    stpvue pipe_A.stp --info        prints dimensions only, no window

Also runs as "cadvue stpvue ..." and "python -m cadvue.stpvue ...".

If Qt does not work on this computer, a simpler window opens by itself;
"--simple" asks for that one directly.

Mouse:  left-drag rotate | middle-drag (or Shift+left) pan | wheel zoom
        left-click a face or edge to see its size

Geometry is read by OpenCASCADE and all values are in millimetres unless you
switch the unit. "Stretch" and "Separate parts" change the picture only; the
reported dimensions always come from the original CAD geometry.
"""
import sys
from dataclasses import dataclass
from pathlib import Path

# _viewer loads Windows' own icuuc.dll first, so it must come before OCP and Qt.
from ._viewer import (UNITS, Part, describe, describe_pick, make_parser, num,  # noqa: F401
                      run, run_simple_window, run_window, xyz)
from . import _viewer

import numpy as np

# ---------------------------------------------------------------- CAD kernel
from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.GCPnts import GCPnts_TangentialDeflection
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_ReturnStatus
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_Orientation, TopAbs_ShapeEnum
from OCP.TopExp import TopExp
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

# These names differ between OpenCASCADE 7.x and 8.x bindings.
try:
    from OCP.TopTools import TopTools_IndexedMapOfShape as ShapeMap
except ImportError:
    from OCP.collections import (
        IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as ShapeMap)
to_face = getattr(TopoDS, "Face_s", None) or TopoDS.Face
to_edge = getattr(TopoDS, "Edge_s", None) or TopoDS.Edge

STEP_SUFFIXES = (".stp", ".step")
FILE_FILTER = "STEP files (*.stp *.step *.STP *.STEP)"


@dataclass(kw_only=True)
class StepPart(Part):
    """One STEP file. Faces and edges are those of the CAD model."""
    n_solids: int = 0

    def count_rows(self):
        return [("Solids", str(self.n_solids))] + super().count_rows()


def _subshapes(shape, kind):
    found = ShapeMap()
    TopExp.MapShapes_s(shape, kind, found)
    return [found.FindKey(i) for i in range(1, found.Extent() + 1)]


def _bounds(shape):
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    if box.IsVoid():
        raise ValueError("the file contains no geometry")
    a, b = box.CornerMin(), box.CornerMax()
    return (np.array([a.X(), a.Y(), a.Z()]), np.array([b.X(), b.Y(), b.Z()]))


def _kind(enum_value):
    return enum_value.name.replace("GeomAbs_", "")


def _radius(adaptor, kind):
    getter = {"Cylinder": "Cylinder", "Sphere": "Sphere", "Circle": "Circle"}.get(kind)
    return getattr(adaptor, getter)().Radius() if getter else None


def load_step(path):
    """Read a STEP file into a Part. Raises ValueError if it cannot be read."""
    path = Path(path)
    reader = STEPControl_Reader()
    if reader.ReadFile(str(path)) != IFSelect_ReturnStatus.IFSelect_RetDone:
        raise ValueError("not a readable STEP file")
    reader.TransferRoots()
    shape = reader.OneShape()
    if shape.IsNull():
        raise ValueError("the file contains no geometry")
    lo, hi = _bounds(shape)

    # Triangulate: chord error of 0.05 % of the model size, 0.2 rad on curves.
    deflection = max(float(np.linalg.norm(hi - lo)) * 5e-4, 1e-6)
    BRepMesh_IncrementalMesh(shape, deflection, False, 0.2, True)

    points, triangles, face_ids, faces_info = [], [], [], []
    count = 0
    for i, sub in enumerate(_subshapes(shape, TopAbs_ShapeEnum.TopAbs_FACE)):
        face = to_face(sub)
        props = GProp_GProps()
        BRepGProp.SurfaceProperties_s(face, props)
        c = props.CentreOfMass()
        surface = BRepAdaptor_Surface(face)
        kind = _kind(surface.GetType())
        flo, fhi = _bounds(face)
        faces_info.append(dict(type=kind, area=props.Mass(), size=fhi - flo,
                               centre=np.array([c.X(), c.Y(), c.Z()]),
                               radius=_radius(surface, kind)))
        location = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(face, location)
        if mesh is None:
            print(f"warning: {path.name}: face {i + 1} could not be meshed",
                  file=sys.stderr)
            continue
        move = location.Transformation()
        for n in range(1, mesh.NbNodes() + 1):
            p = mesh.Node(n).Transformed(move)
            points.append((p.X(), p.Y(), p.Z()))
        flip = face.Orientation() == TopAbs_Orientation.TopAbs_REVERSED
        for n in range(1, mesh.NbTriangles() + 1):
            tri = mesh.Triangle(n)
            a, b, c = (tri.Value(k) - 1 + count for k in (1, 2, 3))
            triangles.append((a, c, b) if flip else (a, b, c))
            face_ids.append(i)
        count += mesh.NbNodes()

    edges, edges_info = [], []
    for sub in _subshapes(shape, TopAbs_ShapeEnum.TopAbs_EDGE):
        edge = to_edge(sub)
        if BRep_Tool.Degenerated_s(edge):
            continue
        curve = BRepAdaptor_Curve(edge)
        sampler = GCPnts_TangentialDeflection(curve, 0.1, deflection)
        line = []
        for n in range(1, sampler.NbPoints() + 1):
            p = sampler.Value(n)
            line.append((p.X(), p.Y(), p.Z()))
        if len(line) < 2:
            continue
        props = GProp_GProps()
        BRepGProp.LinearProperties_s(edge, props)
        kind = _kind(curve.GetType())
        edges.append(np.array(line))
        edges_info.append(dict(type=kind, length=props.Mass(), start=edges[-1][0],
                               end=edges[-1][-1], radius=_radius(curve, kind)))

    solids = _subshapes(shape, TopAbs_ShapeEnum.TopAbs_SOLID)
    volume = None
    if solids:
        props = GProp_GProps()
        BRepGProp.VolumeProperties_s(shape, props)
        volume = props.Mass()
    return StepPart(path=path, points=np.array(points, float).reshape(-1, 3),
                    triangles=np.array(triangles, int).reshape(-1, 3),
                    face_ids=np.array(face_ids, int), edges=edges,
                    faces_info=faces_info, edges_info=edges_info, lo=lo, hi=hi,
                    n_solids=len(solids), volume=volume,
                    area=sum(f["area"] for f in faces_info))



def collect_files(arguments):
    """STEP files named in arguments or found in the folders named there."""
    return _viewer.collect_files(arguments, STEP_SUFFIXES)


def main(argv=None, prog=None):
    parser = make_parser(prog or "stpvue", "View STEP (.stp/.step) files.")
    return run(parser.parse_args(argv), load_step, STEP_SUFFIXES, "stpvue", FILE_FILTER)


if __name__ == "__main__":
    sys.exit(main())
