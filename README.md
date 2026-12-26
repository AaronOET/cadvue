# CADVUE

Python tools that open CAD files, show them in 3D and report their dimensions.

## Installation

```bash
pip install cadvue
pip install -e .          # from a clone of this repository
```

This installs OpenCASCADE (`cadquery-ocp`), PyVista and Qt (`PySide6`, `pyvistaqt`).
Python 3.10 or newer. stlvue reads STL files itself and does not use OpenCASCADE.

## Features

- **stpvue**: View STEP files (`.stp`, `.step`) and measure them
- **stlvue**: View STL files (`.stl`, binary or ASCII) and measure them
- **cadvue**: List the tools and run them

## Usage

### Help and version

```bash
cadvue -h       # list the tools (--help)
cadvue -v       # print the version (--version)
stpvue -h       # options of stpvue (--help)
stlvue -h       # options of stlvue (--help)
```

### stpvue

```bash
stpvue                          # every STEP file in the current folder
stpvue pipe_A.stp pipe_B.stp    # one or more files
stpvue some_folder              # every STEP file in a folder
stpvue pipe_A.stp --info        # print the dimensions, no window
stpvue pipe_A.stp --info --unit m
stpvue pipe_A.stp --simple      # simple window, without Qt
stpvue pipe_A.stp --screenshot view.png
```

Also runs as `cadvue stpvue ...` or `python -m cadvue.stpvue ...`.

In the window:

- left-drag rotates, middle-drag (or Shift + left-drag) pans, the wheel zooms
- clicking a face or edge shows its type, area or length, extent, centroid and radius
- files can be dropped on the window, opened with **Open...** (Ctrl+O), hidden with
  their check box or removed with **Remove**
- the side panel sets the unit (mm, cm, m, inch), the display style and the opacity
- **Stretch** enlarges thin directions on screen; **Auto** chooses it for thin models,
  **True scale** turns it off. **Separate parts** stacks overlapping files apart
- **Save image...** (Ctrl+S) writes a PNG

Stretch and Separate parts change only the picture: every reported value comes from
the original CAD geometry, in millimetres unless another unit is chosen.

If Qt cannot start (for example, a conda environment whose DLLs clash with PySide6),
stpvue prints which libraries were loaded and opens the simple window instead, with
the same picture but no side panel or click-to-measure. In that window `S` toggles the
stretch, `R` fits the view and `Q` quits.

From Python:

```python
from cadvue import stpvue

part = stpvue.load_step("pipe_A.stp")
print(part.size, part.area, part.volume)      # mm, mm², mm³ (None without a solid)
for name, value in stpvue.describe(part, unit="m"):
    print(name, value)
```

### stlvue

```bash
stlvue                          # every STL file in the current folder
stlvue part.stl other.stl       # one or more files
stlvue some_folder              # every STL file in a folder
stlvue part.stl --info          # print the dimensions, no window
stlvue part.stl --file-unit m   # the numbers in the file are metres
```

Also runs as `cadvue stlvue ...` or `python -m cadvue.stlvue ...`. The window, its
controls and the options `--unit`, `--simple` and `--screenshot` are those of stpvue.

An STL file holds only triangles, so stlvue works out the rest:

- **Unit**: STL files have none. stlvue takes it from the header when the exporter
  wrote one there (such as `<stl unit=MM>` or `<stl unit=M>`) and assumes millimetres
  otherwise. `--file-unit mm|cm|m|inch` overrides both. `--info` shows which was used.
- **Faces**: neighbouring triangles that meet at less than 30° are one face, reported
  as Plane or Curved with its area, extent and centroid.
- **Edges**: the borders between faces and the open edges of the mesh. Clicking one
  shows its length and ends; a round loop is reported as a Circle with its radius.
- **Closed**: whether every triangle side is shared by exactly two triangles that face
  the same way. Volume is given only for a closed mesh; otherwise `--info` lists
  the open edges, the sides shared by three or more triangles, or the flipped triangles.
- **Shells**: the number of separate pieces in the file.

From Python:

```python
from cadvue import stlvue

part = stlvue.load_stl("part.stl")              # file_unit="m" to override the unit
print(part.size, part.area, part.volume)        # mm, mm², mm³ (None if not closed)
print(part.closed, part.n_shells, part.unit, part.unit_source)
```

## Tests

```bash
pip install -e ".[dev]"
pytest
```

The stlvue tests also read the sample files in `prototype/STL` when that folder is
present; it is not part of the package.

## License

MIT
