"""
The viewer shared by the cadvue tools: a Qt window with a side panel and
click-to-measure, a simpler window for when Qt cannot start, and the text
output of --info.

A tool supplies a function that reads one file into a Part (all lengths in mm)
and calls make_parser() and run().
"""
import argparse
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path


# ---------------------------------------------------------------- Windows DLLs
def preload_windows_icu():
    """Make Qt use the icuuc.dll that belongs to Windows.

    Qt6Core.dll needs Windows' own icuuc.dll. Conda ships a different library
    under the same name, and when that one is found first PySide6 stops with
    "The specified procedure could not be found". Windows reuses a DLL that is
    already loaded under the same name, so loading the right one first is enough.
    """
    if sys.platform != "win32":
        return None
    import ctypes
    dll = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "icuuc.dll"
    try:
        return ctypes.WinDLL(str(dll))
    except OSError:
        return None                          # explain_qt_failure() reports this


_icu = preload_windows_icu()                 # must run before the imports below

import numpy as np

COLORS = ["#4C8BB8", "#E0953A", "#5FA777", "#B9698F", "#8A7CC2", "#A8894F"]
PICK_COLOR = "#D62828"
UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "inch": 25.4}


@dataclass(kw_only=True)
class Part:
    """One file: a display mesh plus exact measurements, in mm.

    Triangles are grouped into faces (face_ids); edges are polylines drawn on top.
    A tool subclasses Part and lists its own counts in count_rows().
    """
    path: Path
    points: np.ndarray            # (n, 3) face mesh vertices
    triangles: np.ndarray         # (m, 3)
    face_ids: np.ndarray          # (m,) face index of each triangle
    edges: list                   # one (k, 3) polyline per edge
    faces_info: list              # [{type, area, centre, size, radius}]
    edges_info: list              # [{type, length, start, end, radius}]
    lo: np.ndarray
    hi: np.ndarray
    volume: float                 # None when it cannot be told
    area: float
    color: str = COLORS[0]
    visible: bool = True
    offset: np.ndarray = field(default_factory=lambda: np.zeros(3))

    @property
    def size(self):
        return self.hi - self.lo

    def count_rows(self):
        """(name, text) rows shown between the sizes and the area."""
        return [("Faces", str(len(self.faces_info))), ("Edges", str(len(self.edges_info)))]


# ---------------------------------------------------------------- text output
def num(value, digits=6):
    value = 0.0 if abs(value) < 1e-9 else value
    return f"{value:,.{digits}g}" if abs(value) < 1e6 else f"{value:,.0f}"


def xyz(v, scale):
    return "(" + ", ".join(num(c / scale) for c in v) + ")"


def describe(part, unit="mm"):
    s = UNITS[unit]
    rows = [("File", part.path.name)]
    for axis, d, a, b in zip("XYZ", part.size, part.lo, part.hi):
        rows.append((f"{axis} size", f"{num(d / s)} {unit}   [{num(a / s)} to {num(b / s)}]"))
    rows += part.count_rows()
    rows.append(("Total area", f"{num(part.area / s**2)} {unit}²"))
    if part.volume is not None:
        rows.append(("Volume", f"{num(part.volume / s**3)} {unit}³"))
    return rows


def describe_pick(part, what, index, unit="mm"):
    s = UNITS[unit]
    info = (part.faces_info if what == "face" else part.edges_info)[index]
    rows = [("File", part.path.name),
            ("Selected", f"{what} {index + 1} ({info['type']})")]
    if what == "face":
        rows += [("Area", f"{num(info['area'] / s**2)} {unit}²"),
                 ("Extent XYZ", f"{xyz(info['size'], s)} {unit}"),
                 ("Centroid", f"{xyz(info['centre'], s)} {unit}")]
    else:
        rows += [("Length", f"{num(info['length'] / s)} {unit}"),
                 ("Start", f"{xyz(info['start'], s)} {unit}"),
                 ("End", f"{xyz(info['end'], s)} {unit}")]
    if info["radius"] is not None:
        rows.append(("Radius", f"{num(info['radius'] / s)} {unit}"))
    return rows


def collect_files(arguments, suffixes):
    """Files named in arguments, and the files with one of suffixes in named folders."""
    files = []
    for item in arguments:
        p = Path(item)
        if p.is_dir():
            files += sorted(f for f in p.iterdir() if f.suffix.lower() in suffixes)
        else:
            files.append(p)
    return files


def prepare_qt_platform():
    """Locate Qt's display plugin and tell Qt where it is.

    Qt ends the whole program when it cannot find this plugin, so it is tested
    here first. Raises ImportError, naming every place tried, if none works.
    """
    import PySide6
    from PySide6 import QtCore, QtGui       # noqa: F401 (the plugin needs QtGui)
    if sys.platform != "win32":
        return                              # Linux and macOS choose among several
    package = Path(PySide6.__file__).resolve().parent
    info = QtCore.QLibraryInfo
    folders = [package / "plugins",                              # pip
               Path(info.path(info.LibraryPath.PluginsPath)),    # Qt's own answer
               Path(sys.prefix) / "Library/lib/qt6/plugins"]     # conda
    tried = [f"PySide6 {PySide6.__version__}, Qt {QtCore.qVersion()}, in {package}"]
    for folder in dict.fromkeys(folders):
        plugin = folder / "platforms" / "qwindows.dll"
        if not plugin.is_file():
            tried.append(f"  missing: {plugin}")
            continue
        loader = QtCore.QPluginLoader(str(plugin))
        if loader.load():
            QtCore.QCoreApplication.addLibraryPath(str(folder))
            return
        tried.append(f"  unusable: {plugin}\n    {loader.errorString()}")
    raise ImportError("no working display plugin\n" + "\n".join(tried))


def explain_qt_failure(error):
    """Text that shows which DLLs were really loaded when Qt would not start."""
    lines = [f"Qt (PySide6) could not start: {error}", "",
             f"Python    {sys.version.split()[0]}  {sys.executable}"]
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetModuleHandleW.restype = wintypes.HMODULE
        kernel.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR,
                                              wintypes.DWORD]
        lines += [f"Windows   {sys.getwindowsversion().build} (build)",
                  f"Windows icuuc.dll preloaded: {'yes' if _icu else 'NO'}", "DLLs in use:"]
        for name in ("icuuc.dll", "msvcp140.dll", "vcruntime140.dll",
                     "vcruntime140_1.dll", "shiboken6.abi3.dll", "Qt6Core.dll"):
            handle = kernel.GetModuleHandleW(name)
            buffer = ctypes.create_unicode_buffer(1024)
            if handle:
                kernel.GetModuleFileNameW(handle, buffer, 1024)
            lines.append(f"  {name:<20} {buffer.value or '(not loaded)'}")
    lines += ["", "Try a clean environment made with Python from python.org, not conda."]
    return "\n".join(lines)


# ---------------------------------------------------------------- simple window
def run_simple_window(files, load, title="cadvue", screenshot=None):
    """Fallback without Qt: same pictures, no side panel or click-to-measure."""
    import pyvista as pv
    parts = []
    for path in files:
        try:
            parts.append(load(path))
        except Exception as error:
            print(f"{path}: {error}", file=sys.stderr)
    if not parts:
        print("Nothing to show.", file=sys.stderr)
        return 1
    for part in parts:
        print("\n" + "\n".join(f"{n:<11} {v}" for n, v in describe(part)))

    size = np.max([p.hi for p in parts], axis=0) - np.min([p.lo for p in parts], axis=0)
    flat = size < size.max() * 1e-6
    sheet = flat.sum() == 1
    if sheet and len(parts) > 1:             # stack overlapping sheets apart
        axis = min((i for i in range(3) if not flat[i]), key=lambda i: size[i])
        cursor, gap = 0.0, 0.25 * max(p.size[axis] for p in parts)
        for part in parts:
            part.offset[axis] = cursor - part.lo[axis]
            cursor += part.size[axis] + gap
        size[axis] = cursor - gap
    auto = np.array([max(1, round(0.45 * size.max() / d))
                     if sheet and size.max() * 1e-6 < d < size.max() * 0.05 else 1
                     for d in size], float)

    plot = pv.Plotter(title=f"{title} (simple)", window_size=(1200, 750),
                      off_screen=bool(screenshot))
    plot.set_background("white")
    plot.enable_parallel_projection()
    plot.add_axes()
    state = {"stretched": True}

    def draw():
        k = auto if state["stretched"] else np.ones(3)
        for i, part in enumerate(parts):
            color = COLORS[i % len(COLORS)]
            if len(part.triangles):
                mesh = pv.PolyData.from_regular_faces(
                    (part.points + part.offset) * k, part.triangles)
                plot.add_mesh(mesh, name=f"face{i}", color=color, ambient=0.35,
                              reset_camera=False)
            for j, line in enumerate(part.edges):
                plot.add_mesh(pv.lines_from_points((line + part.offset) * k),
                              name=f"edge{i}_{j}", color="#1b1b1b", line_width=2,
                              reset_camera=False)
        notes = [f"stretched {a} x{f:g}" for a, f in zip("XYZ", k) if f != 1]
        if any(p.offset.any() for p in parts):
            notes.append("parts moved apart")
        text = "; ".join(notes) + " (display only)" if notes else "true scale"
        plot.add_text(text + "\nS: stretch / true scale   R: fit   Q: quit",
                      name="note", font_size=9, color="#A33A00")
        plot.reset_camera()

    def toggle():
        state["stretched"] = not state["stretched"]
        draw()
        plot.render()

    draw()
    for i, part in enumerate(parts):         # file names in their own colours
        plot.add_text(part.path.name, position=(0.01, 0.88 - 0.035 * i), viewport=True,
                      font_size=10, color=COLORS[i % len(COLORS)], name=f"file{i}")
    if sheet:
        {2: plot.view_xy, 1: plot.view_xz, 0: plot.view_yz}[int(np.argmax(flat))]()
    else:
        plot.view_isometric()
    plot.add_key_event("s", toggle)
    plot.show(screenshot=screenshot or False)
    return 0


# ---------------------------------------------------------------- window
def run_window(files, load, title="cadvue", file_filter="All files (*)",
               suffixes=(), screenshot=None):
    os.environ.setdefault("QT_API", "pyside6")
    try:
        from PySide6 import QtCore, QtGui, QtWidgets
        prepare_qt_platform()
    except ImportError as error:
        print(explain_qt_failure(error), file=sys.stderr)
        print("\nOpening the simple window instead (no side panel).", file=sys.stderr)
        return run_simple_window(files, load, title, screenshot)
    import pyvista as pv
    import vtk
    from pyvistaqt import QtInteractor

    class Viewer(QtWidgets.QMainWindow):
        def __init__(self):
            super().__init__()
            self.setWindowTitle(title)
            self.resize(1280, 780)
            self.setAcceptDrops(True)
            self.parts, self.actors, self.pick, self.press = [], {}, None, None

            self.plot = QtInteractor(self, auto_update=False)
            self.plot.set_background("white")
            self.plot.enable_parallel_projection()
            self.plot.add_axes()
            self.setCentralWidget(self.plot)
            self.plot.installEventFilter(self)

            self._build_panel()
            self._build_toolbar()

        # ----- controls
        def _build_toolbar(self):
            bar = self.addToolBar("Main")
            bar.setMovable(False)

            def add(text, slot, shortcut=None, tip=None):
                action = bar.addAction(text, slot)
                if shortcut:
                    action.setShortcut(QtGui.QKeySequence(shortcut))
                action.setToolTip(tip or text)
            add("Open...", self.open_dialog, "Ctrl+O")
            add("Remove", self.remove_selected, "Delete", "Remove the selected file from view")
            bar.addSeparator()
            add("Fit", self.fit, "F")
            for name in ("XY", "XZ", "YZ", "Iso"):
                add(name, lambda n=name: self.set_view(n))
            bar.addSeparator()
            add("Save image...", self.save_image, "Ctrl+S")

        def _build_panel(self):
            panel = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout(panel)
            self.list = QtWidgets.QListWidget()
            self.list.setMaximumHeight(170)
            self.list.itemChanged.connect(self._visibility_changed)
            self.list.currentRowChanged.connect(self._row_changed)
            layout.addWidget(QtWidgets.QLabel("Files"))
            layout.addWidget(self.list)

            form = QtWidgets.QFormLayout()
            self.unit = QtWidgets.QComboBox()
            self.unit.addItems(UNITS)
            self.unit.currentTextChanged.connect(self.redraw)
            form.addRow("Unit", self.unit)
            self.style_box = QtWidgets.QComboBox()
            self.style_box.addItems(["Shaded + edges", "Shaded", "Edges only", "Mesh"])
            self.style_box.currentTextChanged.connect(self.redraw)
            form.addRow("Display", self.style_box)
            self.opacity = QtWidgets.QSlider(QtCore.Qt.Horizontal)
            self.opacity.setRange(10, 100)
            self.opacity.setValue(100)
            self.opacity.valueChanged.connect(self.redraw)
            form.addRow("Opacity", self.opacity)
            self.stretch = []
            row = QtWidgets.QHBoxLayout()
            for axis in "XYZ":
                spin = QtWidgets.QDoubleSpinBox()
                spin.setRange(1, 100000)
                spin.setDecimals(1)
                spin.setValue(1)
                spin.setPrefix(f"{axis} ×")
                spin.setKeyboardTracking(False)
                spin.valueChanged.connect(self.redraw_and_fit)
                self.stretch.append(spin)
                row.addWidget(spin)
            form.addRow("Stretch", row)
            row = QtWidgets.QHBoxLayout()
            for text, slot in (("Auto", self.auto_stretch), ("True scale", self.true_scale)):
                button = QtWidgets.QPushButton(text)
                button.clicked.connect(slot)
                row.addWidget(button)
            form.addRow("", row)
            layout.addLayout(form)

            self.separate = QtWidgets.QCheckBox("Separate parts (stack them apart)")
            self.separate.toggled.connect(self.redraw_and_fit)
            self.grid = QtWidgets.QCheckBox("Show dimension grid")
            self.grid.setChecked(True)
            self.grid.toggled.connect(self.redraw)
            layout.addWidget(self.separate)
            layout.addWidget(self.grid)

            self.table = QtWidgets.QTableWidget(0, 2)
            self.table.horizontalHeader().setVisible(False)
            self.table.verticalHeader().setVisible(False)
            self.table.horizontalHeader().setStretchLastSection(True)
            self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
            layout.addWidget(QtWidgets.QLabel("Properties"))
            layout.addWidget(self.table, 1)
            dock = QtWidgets.QDockWidget("Model", self)
            dock.setFeatures(QtWidgets.QDockWidget.DockWidgetMovable)
            dock.setWidget(panel)
            dock.setMinimumWidth(350)
            self.addDockWidget(QtCore.Qt.LeftDockWidgetArea, dock)

        # ----- files
        def load(self, paths):
            errors, first = [], not self.parts
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                for path in paths:
                    try:
                        part = load(path)
                    except Exception as error:
                        errors.append(f"{path}: {error}")
                        continue
                    used = {p.color for p in self.parts}
                    free = [c for c in COLORS if c not in used]
                    part.color = free[0] if free else COLORS[len(self.parts) % len(COLORS)]
                    self.parts.append(part)
                    item = QtWidgets.QListWidgetItem(part.path.name)
                    item.setToolTip(str(part.path))
                    pixmap = QtGui.QPixmap(14, 14)
                    pixmap.fill(QtGui.QColor(part.color))
                    item.setIcon(QtGui.QIcon(pixmap))
                    item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
                    item.setCheckState(QtCore.Qt.Checked)
                    self.list.addItem(item)
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
            if self.parts:
                if first:
                    self._first_view()
                if self.list.currentRow() < 0:
                    self.list.setCurrentRow(0)
                self.redraw_and_fit()
            if errors:
                QtWidgets.QMessageBox.warning(self, "Could not open", "\n".join(errors))

        def _first_view(self):
            """Pick a sensible starting view: flat models face-on, thin ones stretched."""
            size = self._box()[1] - self._box()[0]
            flat = size < size.max() * 1e-6
            if flat.sum() == 1:
                if len(self.parts) > 1:      # overlapping coplanar sheets hide each other
                    self._quietly(self.separate.setChecked, True)
                self._camera({2: "XY", 1: "XZ", 0: "YZ"}[int(np.argmax(flat))])
                self._set_auto()
            else:
                self._camera("Iso")

        def open_dialog(self):
            start = str(self.parts[-1].path.parent) if self.parts else os.getcwd()
            names, _ = QtWidgets.QFileDialog.getOpenFileNames(
                self, "Open files", start, file_filter)
            self.load(names)

        def remove_selected(self):
            row = self.list.currentRow()
            if row >= 0:
                self.pick = None
                self.parts.pop(row)
                self.list.takeItem(row)
                self.redraw_and_fit()
                self._show_properties()

        def dragEnterEvent(self, event):
            if event.mimeData().hasUrls():
                event.acceptProposedAction()

        def dropEvent(self, event):
            self.load(collect_files((u.toLocalFile() for u in event.mimeData().urls()),
                                    suffixes))

        # ----- geometry on screen
        def _quietly(self, setter, value):
            widget = setter.__self__
            widget.blockSignals(True)
            setter(value)
            widget.blockSignals(False)

        def _box(self):
            parts = [p for p in self.parts if p.visible] or self.parts
            return (np.min([p.lo + p.offset for p in parts], axis=0),
                    np.max([p.hi + p.offset for p in parts], axis=0))

        def _place(self):
            """Offsets for 'Separate parts': stack along the thinnest non-flat axis."""
            for p in self.parts:
                p.offset = np.zeros(3)
            shown = [p for p in self.parts if p.visible]
            if not self.separate.isChecked() or len(shown) < 2:
                return
            size = np.max([p.size for p in shown], axis=0)
            axis = min((i for i in range(3) if size[i] > size.max() * 1e-6),
                       key=lambda i: size[i])
            gap, cursor = 0.25 * size[axis], 0.0
            for p in shown:
                p.offset[axis] = cursor - p.lo[axis]
                cursor += p.size[axis] + gap

        def _factors(self):
            return np.array([spin.value() for spin in self.stretch])

        def _set_auto(self):
            self._place()
            lo, hi = self._box()
            size = hi - lo
            for spin, d in zip(self.stretch, size):
                thin = size.max() * 1e-6 < d < size.max() * 0.05
                self._quietly(spin.setValue,
                              max(1, round(0.45 * size.max() / d)) if thin else 1)

        def auto_stretch(self):
            if self.parts:
                self._set_auto()
                self.redraw_and_fit()

        def true_scale(self):
            for spin in self.stretch:
                self._quietly(spin.setValue, 1)
            self.redraw_and_fit()

        def redraw_and_fit(self, *_):
            self.redraw()
            self.fit()

        def redraw(self, *_):
            camera = self.plot.camera.copy() if self.actors else None
            for actor in list(self.actors):
                self.plot.remove_actor(actor, render=False)
            self.actors = {}
            for name in ("pick", "note"):
                self.plot.remove_actor(name, render=False)
            self.plot.remove_bounds_axes()
            self._place()
            k, style = self._factors(), self.style_box.currentText()
            opacity = self.opacity.value() / 100
            for part in self.parts:
                if not part.visible:
                    continue
                if len(part.triangles) and style != "Edges only":
                    mesh = pv.PolyData.from_regular_faces(
                        (part.points + part.offset) * k, part.triangles)
                    mesh = mesh.compute_normals(
                        cell_normals=False, split_vertices=False,
                        consistent_normals=False, auto_orient_normals=False)
                    actor = self.plot.add_mesh(
                        mesh, color=part.color, opacity=opacity, smooth_shading=True,
                        show_edges=style == "Mesh", edge_color="#333333",
                        ambient=0.35, diffuse=0.7, reset_camera=False, render=False)
                    actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
                    self.actors[actor] = (part, "face", part.face_ids)
                if part.edges and style in ("Shaded + edges", "Edges only"):
                    lines, ids = self._polylines(part, range(len(part.edges)), k)
                    actor = self.plot.add_mesh(
                        lines, color="#1b1b1b" if style != "Edges only" else part.color,
                        line_width=2, reset_camera=False, render=False)
                    self.actors[actor] = (part, "edge", ids)
            self._draw_pick(k)
            self._draw_grid(k)
            self._draw_note(k)
            if camera is not None:
                self.plot.camera = camera
            self.plot.renderer.ResetCameraClippingRange()
            self.plot.render()
            self._show_properties()

        @staticmethod
        def _polylines(part, indices, k):
            points, cells, start = [], [], 0
            for i in indices:
                line = part.edges[i]
                points.append((line + part.offset) * k)
                cells += [len(line), *range(start, start + len(line))]
                start += len(line)
            return pv.PolyData(np.vstack(points), lines=cells), np.array(list(indices))

        def _draw_pick(self, k):
            if not self.pick or not self.pick[0].visible:
                return
            part, what, index = self.pick
            if what == "face":
                tris = part.triangles[part.face_ids == index]
                mesh = pv.PolyData.from_regular_faces((part.points + part.offset) * k, tris)
                actor = self.plot.add_mesh(
                    mesh, name="pick", color=PICK_COLOR, opacity=0.55, lighting=False,
                    pickable=False, reset_camera=False, render=False)
                # draw in front of the face it covers
                actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
                actor.mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-4, -4)
            else:
                mesh, _ = self._polylines(part, [index], k)
                self.plot.add_mesh(mesh, name="pick", color=PICK_COLOR, line_width=6,
                                   pickable=False, reset_camera=False, render=False)

        def _draw_grid(self, k):
            shown = [p for p in self.parts if p.visible]
            if not self.grid.isChecked() or not shown:
                return
            unit = self.unit.currentText()
            lo, hi = self._box()
            real = np.column_stack([lo, hi]) / UNITS[unit]
            flat = (hi - lo) < (hi - lo).max() * 1e-6
            # An axis along which parts were moved apart has no true coordinates.
            moved = [any(p.offset[i] for p in shown) for i in range(3)]
            # Skip axes that are too short on screen for readable labels.
            short = (hi - lo) * k < ((hi - lo) * k).max() * 0.08
            show = [not (flat[i] or moved[i] or short[i]) for i in range(3)]
            self.plot.show_bounds(
                bounds=np.column_stack([lo * k, hi * k]).ravel().tolist(),
                axes_ranges=real.ravel().tolist(),
                show_xaxis=show[0], show_yaxis=show[1], show_zaxis=show[2],
                show_xlabels=show[0], show_ylabels=show[1], show_zlabels=show[2],
                xtitle=f"X [{unit}]", ytitle=f"Y [{unit}]", ztitle=f"Z [{unit}]",
                n_xlabels=5, n_ylabels=5, n_zlabels=5, fmt="%.6g",
                location="outer", font_size=11, color="#444444", padding=0.0,
                render=False)

        def _draw_note(self, k):
            notes = []
            if (k != 1).any():
                notes.append("Stretched " + ", ".join(
                    f"{a} ×{num(f)}" for a, f in zip("XYZ", k) if f != 1))
            if any(p.offset.any() for p in self.parts):
                notes.append("Parts moved apart")
            if notes:
                self.plot.add_text("; ".join(notes) + "  (display only)", name="note",
                                   position="upper_left", font_size=10, color="#A33A00",
                                   render=False)

        # ----- camera
        def _camera(self, name):
            {"XY": self.plot.view_xy, "XZ": self.plot.view_xz, "YZ": self.plot.view_yz,
             "Iso": self.plot.view_isometric}[name](render=False)

        def set_view(self, name):
            self._camera(name)
            self.fit()

        def fit(self):
            """Zoom so that the model, at its current orientation, fills the window."""
            if not self.parts:
                self.plot.render()
                return
            k = self._factors()
            lo, hi = (b * k for b in self._box())
            camera = self.plot.camera
            view = np.array(camera.GetDirectionOfProjection())
            up = np.array(camera.GetViewUp())
            right = np.cross(view, up)
            right /= np.linalg.norm(right)
            up = np.cross(right, view)
            corners = np.array([[x, y, z] for x in (lo[0], hi[0])
                                for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
            width, height = np.ptp(corners @ right), np.ptp(corners @ up)
            w, h = self.plot.window_size
            centre, reach = (lo + hi) / 2, max(np.linalg.norm(hi - lo), 1e-6)
            camera.focal_point = centre
            camera.position = centre - view * reach * 2
            camera.up = up
            # leave room for the axis labels
            camera.parallel_scale = max(height, width * h / max(w, 1), reach * 1e-3) / 2 * 1.35
            self.plot.renderer.ResetCameraClippingRange()
            self.plot.render()

        # ----- selection
        def eventFilter(self, source, event):
            if source is self.plot:
                left = getattr(event, "button", lambda: None)() == QtCore.Qt.LeftButton
                if event.type() == QtCore.QEvent.MouseButtonPress and left:
                    self.press = event.position()
                elif event.type() == QtCore.QEvent.MouseButtonRelease and left and self.press:
                    moved = (event.position() - self.press).manhattanLength()
                    where, self.press = event.position(), None
                    if moved < 4:            # a click, not a rotation
                        QtCore.QTimer.singleShot(0, lambda: self.pick_at(where))
            return super().eventFilter(source, event)

        def pick_at(self, where):
            ratio = self.plot.devicePixelRatioF()
            x = where.x() * ratio
            y = (self.plot.height() - where.y() - 1) * ratio
            self.pick = None
            for what, tolerance in (("edge", 0.004), ("face", 0.0005)):
                picker = vtk.vtkCellPicker()
                picker.SetTolerance(tolerance)
                picker.PickFromListOn()
                for actor, (_, kind, _) in self.actors.items():
                    if kind == what:
                        picker.AddPickList(actor)
                if picker.Pick(x, y, 0, self.plot.renderer) and picker.GetCellId() >= 0:
                    part, kind, ids = self.actors[picker.GetActor()]
                    self.pick = (part, kind, int(ids[picker.GetCellId()]))
                    self._quietly(self.list.setCurrentRow, self.parts.index(part))
                    break
            self.redraw()

        # ----- panel updates
        def _visibility_changed(self, item):
            self.parts[self.list.row(item)].visible = item.checkState() == QtCore.Qt.Checked
            self.redraw()

        def _row_changed(self, _):
            self.pick = None
            self.redraw()

        def _show_properties(self):
            row, unit = self.list.currentRow(), self.unit.currentText()
            if self.pick:
                rows = describe_pick(*self.pick, unit)
            elif 0 <= row < len(self.parts):
                rows = describe(self.parts[row], unit)
            else:
                rows = []
            self.table.setRowCount(len(rows))
            for i, pair in enumerate(rows):
                for j, text in enumerate(pair):
                    cell = QtWidgets.QTableWidgetItem(text)
                    cell.setToolTip(text)
                    self.table.setItem(i, j, cell)
            self.table.resizeColumnToContents(0)

        def save_image(self):
            name, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, "Save image", f"{title}.png", "PNG image (*.png)")
            if name:
                self.plot.screenshot(name, scale=2)

        def closeEvent(self, event):
            self.plot.close()
            super().closeEvent(event)

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    viewer = Viewer()
    viewer.show()
    app.processEvents()                      # give the 3D view its real size first
    viewer.load(files)
    if screenshot:
        app.processEvents()
        viewer.plot.screenshot(screenshot, scale=2)
        viewer.close()
        return 0
    return app.exec()


# ---------------------------------------------------------------- command line
def make_parser(prog, description):
    """The options every tool has; a tool may add its own before parsing."""
    parser = argparse.ArgumentParser(prog=prog, description=description)
    parser.add_argument("files", nargs="*", help="files or folders")
    parser.add_argument("--info", action="store_true", help="print dimensions and exit")
    parser.add_argument("--unit", choices=UNITS, default="mm", help="unit for --info")
    parser.add_argument("--simple", action="store_true",
                        help="use the simple window, which does not need Qt")
    parser.add_argument("--screenshot", metavar="PNG", help="save the first view and exit")
    return parser


def run(args, load, suffixes, title, file_filter):
    """Open the window, or print the dimensions with --info. Returns the exit code."""
    if hasattr(sys.stdout, "reconfigure"):   # mm² on a non-UTF-8 Windows console
        sys.stdout.reconfigure(errors="replace")
    files = collect_files(args.files or [Path.cwd()], suffixes)
    if not args.info:
        if args.simple:
            return run_simple_window(files, load, title, args.screenshot)
        return run_window(files, load, title, file_filter, suffixes, args.screenshot)
    if not files:
        print(f"no {' / '.join(suffixes)} files found", file=sys.stderr)
        return 1
    failed = 0
    for path in files:
        try:
            for name, value in describe(load(path), args.unit):
                print(f"{name:<11} {value}")
        except Exception as error:
            failed = 1
            print(f"{path}: {error}", file=sys.stderr)
        print()
    return failed
