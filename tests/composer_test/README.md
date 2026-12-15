# Composer Test Suite

## Overview
UI Composer skeleton for `.kv` files: routing of every file-open path into the composer tab, the composer's
code-editor contract (dirty marker, save, close prompt, read-only, EditorAPI, minimap toggle), the
Split/Code/Preview views, Live Update and Refresh (`source_changed`), device presets and orientation, and
offscreen rendering of the Android chassis.

## Latest Run

- **Run ID**: 20261215T173324Z-dfe222d-dirty
- **Timestamp**: 2026-12-15T17:33:24Z
- **Verdict**: PASSED
- **Passed**: 30 | **Failed**: 0 | **Errors**: 0 | **Skipped**: 0 | **Blocked**: 0
- [Report](../reports/runs/20261215T173324Z-dfe222d-dirty/report.md)

## Historical Runs

| Run ID | Timestamp | Verdict | Passed | Failed | Errors | Skipped | Blocked | Report |
|--------|-----------|---------|--------|--------|--------|---------|---------|--------|
| 20261215T173324Z-dfe222d-dirty | 2026-12-15T17:33:24Z | PASSED | 30 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261215T173324Z-dfe222d-dirty/report.md) |
| 20261212T214051Z-a31518a-dirty | 2026-12-12T21:40:51Z | PASSED | 30 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261212T214051Z-a31518a-dirty/report.md) |
| 20261204T232454Z-30aa4d2-dirty | 2026-12-04T23:24:54Z | PASSED | 30 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261204T232454Z-30aa4d2-dirty/report.md) |
| 20261204T230733Z-30aa4d2-dirty | 2026-12-04T23:07:33Z | PASSED | 30 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261204T230733Z-30aa4d2-dirty/report.md) |
| 20261204T230237Z-30aa4d2-dirty | 2026-12-04T23:02:37Z | PASSED | 30 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261204T230237Z-30aa4d2-dirty/report.md) |
| 20261203T120512Z-21590bf-dirty | 2026-12-03T12:05:12Z | PASSED | 30 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261203T120512Z-21590bf-dirty/report.md) |
| 20261203T112311Z-21590bf-dirty | 2026-12-03T11:23:11Z | PASSED | 89 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261203T112311Z-21590bf-dirty/report.md) |

## Scope & Limitations
- **In scope**: `android/compose_screen/` (`__init__.py`, `devices.py`, `phone_chassis.py`, `ui_composer.py`),
  `.kv` routing in `editor/Ironica/tab_editor.py`, `EditorContainer.current_editor` in
  `editor/Ironica/ui_build.py`
- **Out of scope**: `.kv` parsing and preview rendering (not implemented yet)
- **Known limitations**: Qt runs on the offscreen platform; the chassis is checked for non-null output, not
  pixel-compared
- **Manual verification needed**: chassis appearance on HiDPI screens and across themes

## Failure Reproduction
```bash
./tests/run_tests.sh --suite composer
```
