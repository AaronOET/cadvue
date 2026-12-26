# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

---

## [0.1.0] - 2026-12-26

### Added

- `stpvue`: desktop viewer for STEP files (.stp / .step), read with OpenCASCADE. Opens several files at once, shows their size, faces, edges, area and volume, and the size of a face or edge clicked in the view. Units mm, cm, m or inch; display stretch and "separate parts" for thin or overlapping models; dimension grid; save image. `--info` prints the dimensions without a window, and a simpler window opens when Qt cannot start.
- `cadvue` command that lists the tools and runs them (`cadvue stpvue ...`).
