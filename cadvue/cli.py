"""
Top-level `cadvue` command.

    cadvue                  list the tools
    cadvue -h               the same (also --help)
    cadvue -v               print the version (also --version)
    cadvue TOOL [options]   run one tool, e.g. `cadvue stpvue model.stp`
"""

import importlib
import importlib.metadata
import sys

from . import TOOLS


def _version():
    try:
        return importlib.metadata.version("cadvue")
    except importlib.metadata.PackageNotFoundError:
        from . import __version__
        return __version__


def _usage():
    lines = [f"cadvue {_version()} - view CAD files and report their dimensions", "",
             "usage: cadvue TOOL [options]    (or run the tool as its own command)", "",
             "tools:"]
    lines += [f"  {name:<10} {text}" for name, text in TOOLS.items()]
    lines += ["", "options:",
              "  -h, --help     show this help message and exit",
              "  -v, --version  print the version and exit"]
    lines += ["", "Run 'cadvue TOOL -h' for the options of a tool."]
    return "\n".join(lines)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(_usage())
        return 0
    if args[0] in ("-v", "--version"):
        print(f"cadvue {_version()}")
        return 0
    if args[0] not in TOOLS:
        print(f"cadvue: unknown tool {args[0]!r}\n\n{_usage()}", file=sys.stderr)
        return 2
    try:
        module = importlib.import_module(f".{args[0]}", __package__)
    except ImportError as error:
        print(f"cadvue: {args[0]} needs a package that is not installed: {error}",
              file=sys.stderr)
        return 1
    return module.main(args[1:], prog=args[0])


if __name__ == "__main__":
    sys.exit(main())
