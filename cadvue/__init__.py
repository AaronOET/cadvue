"""
CADVUE - View CAD files and report their dimensions.

Tools (each is a module and a command of the same name):

    stpvue      STEP file (.stp / .step) viewer, read with OpenCASCADE
    stlvue      STL file (.stl, binary or ASCII) viewer

The tools are imported on first use (``cadvue.stpvue`` loads the CAD kernel).
"""

import importlib

__version__ = "1.0.0"

TOOLS = {
    "stpvue": "View STEP files (.stp / .step) and report their dimensions",
    "stlvue": "View STL files (.stl) and report their dimensions",
}

__all__ = list(TOOLS)


def __getattr__(name):
    if name in TOOLS:
        return importlib.import_module(f".{name}", __name__)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
