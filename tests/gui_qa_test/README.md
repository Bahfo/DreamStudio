# GUI QA Suite (gui_qa)

## Overview
Live end-to-end quality-assurance walk of the real DreamStudio window: every widget, every service, and every code-editor feature is driven through QTest mouse/keyboard events in offscreen mode, and product bugs are reported as failing tests.

## Scope
- The real `DreamStudio` main window is built exactly the way startup phase 8 builds it (`config/phases.py::phase_main_window`): session `qapp` only, `ServiceRegistry` with `config`, `theme_content`, `resource_manager`, `base_dir`, and `WorkspaceService`, `setEnabled(True)`, `show()`, and one `ui_ready` emission after show.
- Each test class gets its own window so one crash cannot poison the next class.
- Coverage spans the shell chrome (title bar, options bar, sidebars, status bar), all registered side panels, the tab editor, the bottom dock (terminal / Problems), `menus.json` actions, find & replace, the source-control service against a real git repo in the temp workspace, every service on the registry, and the full code-editor feature surface (keys, dirty/save, zoom, breakpoints, debug markers, color swatches, occurrences, brace highlight, navigation, context menu, hover, snippets, completion stack, minimap, diagnostics ruler, folding, languages, retheme, analysis overlays).
- Side-panel float/dock is covered by `test_panel_float.py`: a panel must open in a standalone top-level window, keep its content working while detached, and return to the exact slot it was registered in when the float button is pressed again (or when the floating window is closed).
- Every custom widget in `editor/widgets/` is built, painted, and driven through its public API.
- Adversarial combos and race probes (rapid toggles, typing while panels toggle, open/close storms, resize stress) assert consistent end states.

## Limitations (offscreen cursor)
- `QT_QPA_PLATFORM=offscreen` is forced by `tests/conftest.py`, so the operating-system pointer never moves and there are no screenshot diffs.
- Paint quality that only a person can see (repaint flicker, animation smoothness, exact pixel art) is out of scope for this suite.
- Native modal dialogs are never clicked raw; `harness.modal_guard` stubs `QFileDialog` / `QInputDialog` / `QColorDialog` getters locally per test.
- Menu popups with no offscreen geometry fall back to triggering their `QAction` directly; a missing popup geometry is not treated as a product failure.

## Rules
- Product bugs this suite finds stay as failing tests. They are not patched in the same change, and assertions are not weakened to hide them.
- No new packages; pytest-qt is not installed — the `qapp` fixture from `tests/conftest.py` is used.
- Bounded `processEvents()` loops (`harness.pump` / `pump_until`) only — never `time.sleep()`.
- App-quit actions (`set_exit`, `set_close_dreamstudio`, title-bar close) are never invoked.

## Phases
1. **Scaffolding** — `harness.py` primitives, suite `conftest.py` fixtures, window smoke tests.
2. **Shell & layout** — `test_shell_chrome.py`, `test_layout_glitches.py`, `test_native_terminal.py`.
3. **Panels, editor, dock, menus** — `test_side_panels.py`, `test_panel_float.py`, `test_properties_theme.py`, `test_problems_icons.py`, `test_editor_interaction.py`, `test_bottom_dock.py`, `test_menus.py`.
4. **Services** — `test_services.py`, `test_search_service.py`, `test_source_control.py`, `test_source_control_live.py`, `test_explorer_flow.py`.
5. **Editor batteries** — `test_code_editor_core.py`, `test_code_editor_markers.py`, `test_code_editor_navigation.py`, `test_code_editor_completion.py`, `test_code_editor_dressing.py`.
6. **Races & widget battery** — `test_race_conditions.py`, `test_widget_battery.py`, README finalization.
7. **Keyboard shortcuts** — `test_shortcuts_live.py`: shortcuts pressed on the live window, menu key display, Help > View Shortcuts.

## Latest Run

- **Run ID**: 20261216T215729Z-9af8c72-dirty
- **Timestamp**: 2026-12-16T21:57:29Z
- **Verdict**: FAILED
- **Passed**: 838 | **Failed**: 1 | **Errors**: 0 | **Skipped**: 1 | **Blocked**: 0
- [Report](../reports/runs/20261216T215729Z-9af8c72-dirty/report.md)

## Historical Runs

| Run ID | Timestamp | Verdict | Passed | Failed | Errors | Skipped | Blocked | Report |
|--------|-----------|---------|--------|--------|--------|---------|---------|--------|
| 20261216T215729Z-9af8c72-dirty | 2026-12-16T21:57:29Z | FAILED | 838 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261216T215729Z-9af8c72-dirty/report.md) |
| 20261216T182812Z-9af8c72-dirty | 2026-12-16T18:28:12Z | INTERRUPTED | 0 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261216T182812Z-9af8c72-dirty/report.md) |
| 20261216T181414Z-9af8c72-dirty | 2026-12-16T18:14:14Z | INTERRUPTED | 0 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261216T181414Z-9af8c72-dirty/report.md) |
| 20261215T220902Z-caf04b5-dirty | 2026-12-15T22:09:02Z | INTERRUPTED | 0 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261215T220902Z-caf04b5-dirty/report.md) |
| 20261215T214812Z-caf04b5-dirty | 2026-12-15T21:48:12Z | FAILED | 784 | 4 | 0 | 1 | 0 | [Report](../reports/runs/20261215T214812Z-caf04b5-dirty/report.md) |
| 20261215T212909Z-caf04b5-dirty | 2026-12-15T21:29:09Z | INTERRUPTED | 0 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261215T212909Z-caf04b5-dirty/report.md) |
| 20261215T205754Z-50de6ed-dirty | 2026-12-15T20:57:54Z | FAILED | 774 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261215T205754Z-50de6ed-dirty/report.md) |
| 20261215T173411Z-dfe222d-dirty | 2026-12-15T17:34:11Z | FAILED | 774 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261215T173411Z-dfe222d-dirty/report.md) |
| 20261215T170724Z-dfe222d-dirty | 2026-12-15T17:07:24Z | INTERRUPTED | 0 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261215T170724Z-dfe222d-dirty/report.md) |
| 20261214T220056Z-7696795-dirty | 2026-12-14T22:00:56Z | FAILED | 758 | 11 | 0 | 1 | 0 | [Report](../reports/runs/20261214T220056Z-7696795-dirty/report.md) |
| 20261213T195803Z-a31518a-dirty | 2026-12-13T19:58:03Z | FAILED | 748 | 11 | 0 | 1 | 0 | [Report](../reports/runs/20261213T195803Z-a31518a-dirty/report.md) |
| 20261212T214310Z-a31518a-dirty | 2026-12-12T21:43:10Z | FAILED | 743 | 11 | 0 | 1 | 0 | [Report](../reports/runs/20261212T214310Z-a31518a-dirty/report.md) |
| 20261212T213723Z-a31518a-dirty | 2026-12-12T21:37:23Z | INTERRUPTED | 0 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261212T213723Z-a31518a-dirty/report.md) |
| 20261212T213004Z-a31518a-dirty | 2026-12-12T21:30:04Z | INTERRUPTED | 0 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261212T213004Z-a31518a-dirty/report.md) |
| 20261212T210855Z-a31518a-dirty | 2026-12-12T21:08:55Z | FAILED | 743 | 11 | 0 | 1 | 0 | [Report](../reports/runs/20261212T210855Z-a31518a-dirty/report.md) |
| 20261212T210732Z-a31518a-dirty | 2026-12-12T21:07:32Z | INTERRUPTED | 0 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261212T210732Z-a31518a-dirty/report.md) |
| 20261212T205458Z-a31518a-dirty | 2026-12-12T20:54:58Z | INFRASTRUCTURE ERROR | 80 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261212T205458Z-a31518a-dirty/report.md) |
| 20261212T113748Z-2a7e68e-dirty | 2026-12-12T11:37:48Z | FAILED | 743 | 11 | 0 | 1 | 0 | [Report](../reports/runs/20261212T113748Z-2a7e68e-dirty/report.md) |
| 20261212T105407Z-2a7e68e-dirty | 2026-12-12T10:54:07Z | FAILED | 682 | 11 | 0 | 1 | 0 | [Report](../reports/runs/20261212T105407Z-2a7e68e-dirty/report.md) |
| 20261205T190147Z-ce5df9c-dirty | 2026-12-05T19:01:47Z | FAILED | 669 | 11 | 0 | 1 | 0 | [Report](../reports/runs/20261205T190147Z-ce5df9c-dirty/report.md) |
| 20261205T142736Z-ce5df9c-dirty | 2026-12-05T14:27:36Z | FAILED | 648 | 11 | 0 | 1 | 0 | [Report](../reports/runs/20261205T142736Z-ce5df9c-dirty/report.md) |
| 20261205T130253Z-ce5df9c-dirty | 2026-12-05T13:02:53Z | FAILED | 619 | 12 | 0 | 1 | 0 | [Report](../reports/runs/20261205T130253Z-ce5df9c-dirty/report.md) |
| 20261205T113143Z-ce5df9c-dirty | 2026-12-05T11:31:43Z | FAILED | 619 | 12 | 0 | 1 | 0 | [Report](../reports/runs/20261205T113143Z-ce5df9c-dirty/report.md) |
| 20261205T090752Z-eb0925f-dirty | 2026-12-05T09:07:52Z | FAILED | 601 | 11 | 0 | 1 | 0 | [Report](../reports/runs/20261205T090752Z-eb0925f-dirty/report.md) |
| 20261204T232454Z-30aa4d2-dirty | 2026-12-04T23:24:54Z | FAILED | 601 | 11 | 0 | 1 | 0 | [Report](../reports/runs/20261204T232454Z-30aa4d2-dirty/report.md) |
| 20261204T230733Z-30aa4d2-dirty | 2026-12-04T23:07:33Z | FAILED | 600 | 12 | 0 | 1 | 0 | [Report](../reports/runs/20261204T230733Z-30aa4d2-dirty/report.md) |
| 20261204T230237Z-30aa4d2-dirty | 2026-12-04T23:02:37Z | INFRASTRUCTURE ERROR | 111 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261204T230237Z-30aa4d2-dirty/report.md) |
| 20261204T214002Z-312bf92-dirty | 2026-12-04T21:40:02Z | FAILED | 600 | 11 | 0 | 1 | 0 | [Report](../reports/runs/20261204T214002Z-312bf92-dirty/report.md) |
| 20261204T140112Z-312bf92-dirty | 2026-12-04T14:01:12Z | INTERRUPTED | 0 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261204T140112Z-312bf92-dirty/report.md) |
| 20261204T134723Z-312bf92-dirty | 2026-12-04T13:47:23Z | INTERRUPTED | 0 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261204T134723Z-312bf92-dirty/report.md) |
| 20261204T132936Z-822ea3c-dirty | 2026-12-04T13:29:36Z | INFRASTRUCTURE ERROR | 389 | 7 | 0 | 0 | 0 | [Report](../reports/runs/20261204T132936Z-822ea3c-dirty/report.md) |
| 20261204T132311Z-822ea3c-dirty | 2026-12-04T13:23:11Z | INFRASTRUCTURE ERROR | 160 | 1 | 0 | 0 | 0 | [Report](../reports/runs/20261204T132311Z-822ea3c-dirty/report.md) |
| 20261203T174604Z-ce19c0f-dirty | 2026-12-03T17:46:04Z | FAILED | 462 | 8 | 0 | 1 | 0 | [Report](../reports/runs/20261203T174604Z-ce19c0f-dirty/report.md) |
| 20261203T162811Z-01d32cf-dirty | 2026-12-03T16:28:11Z | FAILED | 462 | 8 | 0 | 1 | 0 | [Report](../reports/runs/20261203T162811Z-01d32cf-dirty/report.md) |
| 20261203T152326Z-af02e1d-dirty | 2026-12-03T15:23:26Z | FAILED | 462 | 8 | 0 | 1 | 0 | [Report](../reports/runs/20261203T152326Z-af02e1d-dirty/report.md) |
| 20261203T112353Z-21590bf-dirty | 2026-12-03T11:23:53Z | FAILED | 462 | 8 | 0 | 1 | 0 | [Report](../reports/runs/20261203T112353Z-21590bf-dirty/report.md) |
| 20261203T083950Z-21590bf-dirty | 2026-12-03T08:39:50Z | INTERRUPTED | 0 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261203T083950Z-21590bf-dirty/report.md) |
| 20261202T193134Z-5d12d42-dirty | 2026-12-02T19:31:34Z | FAILED | 446 | 9 | 0 | 1 | 0 | [Report](../reports/runs/20261202T193134Z-5d12d42-dirty/report.md) |
| 20261202T185353Z-5d12d42-dirty | 2026-12-02T18:53:53Z | FAILED | 445 | 9 | 0 | 1 | 0 | [Report](../reports/runs/20261202T185353Z-5d12d42-dirty/report.md) |
| 20261202T175230Z-937d033-dirty | 2026-12-02T17:52:30Z | FAILED | 443 | 9 | 0 | 1 | 0 | [Report](../reports/runs/20261202T175230Z-937d033-dirty/report.md) |
| 20261202T171550Z-937d033-dirty | 2026-12-02T17:15:50Z | FAILED | 423 | 9 | 0 | 1 | 0 | [Report](../reports/runs/20261202T171550Z-937d033-dirty/report.md) |
| 20261202T164130Z-937d033-dirty | 2026-12-02T16:41:31Z | FAILED | 423 | 9 | 0 | 1 | 0 | [Report](../reports/runs/20261202T164130Z-937d033-dirty/report.md) |
| 20261202T161229Z-937d033-dirty | 2026-12-02T16:12:29Z | FAILED | 415 | 9 | 0 | 1 | 0 | [Report](../reports/runs/20261202T161229Z-937d033-dirty/report.md) |
| 20261128T214746Z-c74e0c2-dirty | 2026-11-28T21:47:46Z | FAILED | 405 | 9 | 0 | 1 | 0 | [Report](../reports/runs/20261128T214746Z-c74e0c2-dirty/report.md) |
| 20261126T191128Z-9ae1996-dirty | 2026-11-26T19:11:28Z | FAILED | 404 | 9 | 0 | 1 | 0 | [Report](../reports/runs/20261126T191128Z-9ae1996-dirty/report.md) |
| 20261126T162322Z-9ae1996-dirty | 2026-11-26T16:23:22Z | FAILED | 403 | 9 | 0 | 1 | 0 | [Report](../reports/runs/20261126T162322Z-9ae1996-dirty/report.md) |
| 20261126T160042Z-9ae1996-dirty | 2026-11-26T16:00:42Z | FAILED | 403 | 9 | 0 | 1 | 0 | [Report](../reports/runs/20261126T160042Z-9ae1996-dirty/report.md) |
| 20261126T151527Z-9ae1996-dirty | 2026-11-26T15:15:27Z | FAILED | 401 | 9 | 0 | 1 | 0 | [Report](../reports/runs/20261126T151527Z-9ae1996-dirty/report.md) |
| 20261126T150342Z-9ae1996-dirty | 2026-11-26T15:03:42Z | FAILED | 401 | 9 | 0 | 1 | 0 | [Report](../reports/runs/20261126T150342Z-9ae1996-dirty/report.md) |
| 20261126T131207Z-9ae1996-dirty | 2026-11-26T13:12:07Z | FAILED | 373 | 9 | 0 | 1 | 0 | [Report](../reports/runs/20261126T131207Z-9ae1996-dirty/report.md) |
| 20261126T124812Z-9ae1996-dirty | 2026-11-26T12:48:12Z | FAILED | 373 | 9 | 0 | 1 | 0 | [Report](../reports/runs/20261126T124812Z-9ae1996-dirty/report.md) |
| 20261120T084800Z-69b0e25-dirty | 2026-11-20T08:48:00Z | FAILED | 368 | 9 | 0 | 1 | 0 | [Report](../reports/runs/20261120T084800Z-69b0e25-dirty/report.md) |
| 20261120T082016Z-69b0e25-dirty | 2026-11-20T08:20:16Z | INTERRUPTED | 0 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261120T082016Z-69b0e25-dirty/report.md) |
| 20261120T075846Z-69b0e25-dirty | 2026-11-20T07:58:46Z | FAILED | 363 | 12 | 0 | 1 | 0 | [Report](../reports/runs/20261120T075846Z-69b0e25-dirty/report.md) |
| 20261120T075124Z-69b0e25-dirty | 2026-11-20T07:51:24Z | INTERRUPTED | 0 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261120T075124Z-69b0e25-dirty/report.md) |
| 20261118T210857Z-13306b6-dirty | 2026-11-18T21:08:57Z | FAILED | 356 | 13 | 0 | 1 | 0 | [Report](../reports/runs/20261118T210857Z-13306b6-dirty/report.md) |

## Known Product Findings
The failures below are real product defects. They are deliberately left as failing tests; the product code is **not** patched by this suite.

| Test | Area | Finding |
|------|------|---------|
| `test_menus.py::TestMenuActionContract::test_every_menu_action_exists_on_window` | Menus | 74 of 119 menu actions have no implementation on the window (66 of them fall back to `generic_callback`). |
| `test_menus.py::TestMenuActionContract::test_menu_qactions_are_connected` | Menus | Menu `QAction`s are created but left disconnected, so the menu entry does nothing when triggered. |
| `test_search_service.py::TestSearchEngine::test_glob_query` | Search | The search engine compiles glob queries and applies them to file *contents* instead of treating them as a file-path filter. |
| `test_search_service.py::TestSearchEngine::test_empty_query_returns_nothing` | Search | An empty query returns every line of every file instead of no results. |
| `test_search_service.py::TestFindReplaceWidget::test_ctrl_f_opens_popup` | Search | No `Ctrl+F` shortcut is registered anywhere in the IDE, so the find-and-replace popup cannot be opened with the keyboard. |
| `test_code_editor_core.py::TestZoomAndFonts::test_is_zoomed_reports_the_state` | Code editor | `CodeEditor.is_zoomed()` only assigns the private `_is_zoomed` flag and returns `None`, so no caller can detect a zoomed editor. |
| `test_side_panels.py::TestFileOutlinePanel::test_outline_title_is_human_readable` | Side panels | `file_outline` is missing from `VerticalMenusAPI._TITLES`, so the outline panel shows a machine key instead of a human-readable title. |
| `test_shell_chrome.py::TestOptionsBar::test_run_menu_actions_exist` | Shell chrome | The Run menu exposes `_run_and_debug_file`, which is not implemented on the window. |
| `test_shell_chrome.py::TestOptionsBar::test_find_in_file_button_opens_find_replace` | Shell chrome | The options-bar "Find in File" button calls `_toggle_nodes_editor` instead of opening find-and-replace. |
| `test_shell_chrome.py::TestSidebarToggles::test_panel_toggles_flip_visibility` | Shell chrome | The sidebar and status-bar toggles never hide an already-visible panel (`EditorAPI._toggle_panel` only ever shows). |
| `test_source_control.py::TestSourceControlPanel::test_clean_repo_reports_no_changes` | Source control | The source-control panel lists the IDE's own `.ds/` metadata as untracked "Added" files, so a clean repository is never reported as clean. |
| `test_source_control.py::TestSourceControlPanel::test_editor_edit_reaches_the_panel` | Source control | The source-control panel ignores unsaved editor buffers, so an edited-but-unsaved file never appears in the changes tree. |
| `test_widget_battery.py::TestSegmentedProgressBar::test_string_colours_are_rejected_by_the_paint_routine` | Widgets | `SegmentedProgressBar.paintEvent` hands the segment colour straight to `QPainter.fillRect`, which only accepts a `QColor`; a colour string raises a `TypeError` inside the paint event and aborts the whole IDE process. |

## Failure Reproduction
Run the whole suite:
```bash
./tests/run_tests.sh --suite gui_qa
```

Or a single module / test directly with pytest:
```bash
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m pytest tests/gui_qa_test/test_menus.py -v --tb=long
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m pytest "tests/gui_qa_test/test_menus.py::TestMenuActionContract::test_every_menu_action_exists_on_window" -v --tb=long
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m pytest tests/gui_qa_test/test_panel_float.py -v --tb=long
```
