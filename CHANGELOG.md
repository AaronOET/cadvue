# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

---

## [1.0.0] - 2026-12-27

### Added

- `stlvue`: desktop viewer for STL files (.stl, binary or ASCII), in the same window as `stpvue`. Joins triangles into faces at a 30° feature angle and draws their borders, so a face or edge can be clicked and measured; round loops are reported as circles with their radius. Reports triangles, vertices, shells, whether the mesh is closed (open edges, sides shared by three or more triangles, flipped triangles), area and, for a closed mesh, volume. Takes the unit from the file header (`<stl unit=MM>`), else mm; `--file-unit` overrides it. No OpenCASCADE needed.

### Changed

- The viewer window, the simple window and `--info` moved from `stpvue` into `cadvue/_viewer.py`, shared by both tools. `stpvue` looks and works as before.

---

## [0.1.0] - 2026-12-26

### Added

- `stpvue`: desktop viewer for STEP files (.stp / .step), read with OpenCASCADE. Opens several files at once, shows their size, faces, edges, area and volume, and the size of a face or edge clicked in the view. Units mm, cm, m or inch; display stretch and "separate parts" for thin or overlapping models; dimension grid; save image. `--info` prints the dimensions without a window, and a simpler window opens when Qt cannot start.
- `cadvue` command that lists the tools and runs them (`cadvue stpvue ...`).
