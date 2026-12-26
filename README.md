# CADVUE

Python tools that open CAD files, show them in 3D and report their dimensions.

## Installation

```bash
pip install cadvue
pip install -e .          # from a clone of this repository
```

This installs OpenCASCADE (`cadquery-ocp`), PyVista and Qt (`PySide6`, `pyvistaqt`).
Python 3.10 or newer.

## Features

- **stpvue**: View STEP files (`.stp`, `.step`) and measure them
- **cadvue**: List the tools and run them

## Usage

### Help and version

```bash
cadvue -h       # list the tools (--help)
cadvue -v       # print the version (--version)
stpvue -h       # options of stpvue (--help)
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

## Tests

```bash
pip install -e ".[dev]"
pytest
```

## License

MIT
