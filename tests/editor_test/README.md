# Editor Test Suite

## Overview
Tests for the Ironica code editor: CodeEditor loading/saving, dirty-state propagation, encoding fallback, tab lifecycle and deduplication, binary/fallback tabs, the EditorAPI facade, DiagnosticStore merge policy, and the dirty→git-scan fan-out.

## Latest Run

- **Run ID**: 20261216T215011Z-9af8c72-dirty
- **Timestamp**: 2026-12-16T21:50:11Z
- **Verdict**: PASSED
- **Passed**: 375 | **Failed**: 0 | **Errors**: 0 | **Skipped**: 1 | **Blocked**: 0
- [Report](../reports/runs/20261216T215011Z-9af8c72-dirty/report.md)

## Historical Runs

| Run ID | Timestamp | Verdict | Passed | Failed | Errors | Skipped | Blocked | Report |
|--------|-----------|---------|--------|--------|--------|---------|---------|--------|
| 20261216T215011Z-9af8c72-dirty | 2026-12-16T21:50:11Z | PASSED | 375 | 0 | 0 | 1 | 0 | [Report](../reports/runs/20261216T215011Z-9af8c72-dirty/report.md) |
| 20261216T181303Z-9af8c72-dirty | 2026-12-16T18:13:03Z | PASSED | 371 | 0 | 0 | 1 | 0 | [Report](../reports/runs/20261216T181303Z-9af8c72-dirty/report.md) |
| 20261215T214619Z-caf04b5-dirty | 2026-12-15T21:46:19Z | PASSED | 357 | 0 | 0 | 1 | 0 | [Report](../reports/runs/20261215T214619Z-caf04b5-dirty/report.md) |
| 20261215T212728Z-caf04b5-dirty | 2026-12-15T21:27:28Z | PASSED | 357 | 0 | 0 | 1 | 0 | [Report](../reports/runs/20261215T212728Z-caf04b5-dirty/report.md) |
| 20261215T205602Z-50de6ed-dirty | 2026-12-15T20:56:02Z | PASSED | 337 | 0 | 0 | 1 | 0 | [Report](../reports/runs/20261215T205602Z-50de6ed-dirty/report.md) |
| 20261215T173136Z-dfe222d-dirty | 2026-12-15T17:31:36Z | FAILED | 332 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261215T173136Z-dfe222d-dirty/report.md) |
| 20261215T170724Z-dfe222d-dirty-2 | 2026-12-15T17:07:24Z | FAILED | 297 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261215T170724Z-dfe222d-dirty-2/report.md) |
| 20261214T215913Z-7696795-dirty | 2026-12-14T21:59:13Z | FAILED | 289 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261214T215913Z-7696795-dirty/report.md) |
| 20261213T212100Z-a31518a-dirty | 2026-12-13T21:21:01Z | FAILED | 282 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261213T212100Z-a31518a-dirty/report.md) |
| 20261213T194444Z-a31518a-dirty | 2026-12-13T19:44:44Z | FAILED | 282 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261213T194444Z-a31518a-dirty/report.md) |
| 20261212T213954Z-a31518a-dirty | 2026-12-12T21:39:54Z | FAILED | 282 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261212T213954Z-a31518a-dirty/report.md) |
| 20261212T213426Z-a31518a-dirty | 2026-12-12T21:34:26Z | FAILED | 273 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261212T213426Z-a31518a-dirty/report.md) |
| 20261212T212703Z-a31518a-dirty | 2026-12-12T21:27:03Z | FAILED | 260 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261212T212703Z-a31518a-dirty/report.md) |
| 20261212T205120Z-a31518a-dirty | 2026-12-12T20:51:20Z | FAILED | 253 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261212T205120Z-a31518a-dirty/report.md) |
| 20261212T202224Z-2a7e68e-dirty | 2026-12-12T20:22:24Z | FAILED | 246 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261212T202224Z-2a7e68e-dirty/report.md) |
| 20261212T200307Z-2a7e68e-dirty | 2026-12-12T20:03:07Z | FAILED | 245 | 2 | 0 | 1 | 0 | [Report](../reports/runs/20261212T200307Z-2a7e68e-dirty/report.md) |
| 20261212T194204Z-2a7e68e-dirty | 2026-12-12T19:42:04Z | FAILED | 228 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261212T194204Z-2a7e68e-dirty/report.md) |
| 20261212T124648Z-2a7e68e-dirty | 2026-12-12T12:46:48Z | FAILED | 228 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261212T124648Z-2a7e68e-dirty/report.md) |
| 20261212T120549Z-2a7e68e-dirty | 2026-12-12T12:05:49Z | FAILED | 227 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261212T120549Z-2a7e68e-dirty/report.md) |
| 20261212T115504Z-2a7e68e-dirty | 2026-12-12T11:55:04Z | FAILED | 225 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261212T115504Z-2a7e68e-dirty/report.md) |
| 20261212T113749Z-2a7e68e-dirty | 2026-12-12T11:37:49Z | FAILED | 223 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261212T113749Z-2a7e68e-dirty/report.md) |
| 20261212T105159Z-2a7e68e-dirty | 2026-12-12T10:51:59Z | FAILED | 223 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261212T105159Z-2a7e68e-dirty/report.md) |
| 20261212T102240Z-2a7e68e-dirty | 2026-12-12T10:22:40Z | FAILED | 223 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261212T102240Z-2a7e68e-dirty/report.md) |
| 20261211T164302Z-2a7e68e-dirty | 2026-12-11T16:43:02Z | FAILED | 198 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261211T164302Z-2a7e68e-dirty/report.md) |
| 20261211T164019Z-2a7e68e-dirty | 2026-12-11T16:40:19Z | FAILED | 185 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261211T164019Z-2a7e68e-dirty/report.md) |
| 20261205T190037Z-ce5df9c-dirty | 2026-12-05T19:00:37Z | FAILED | 185 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261205T190037Z-ce5df9c-dirty/report.md) |
| 20261205T142656Z-ce5df9c-dirty | 2026-12-05T14:26:56Z | FAILED | 185 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261205T142656Z-ce5df9c-dirty/report.md) |
| 20261205T130201Z-ce5df9c-dirty | 2026-12-05T13:02:01Z | FAILED | 185 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261205T130201Z-ce5df9c-dirty/report.md) |
| 20261205T113047Z-ce5df9c-dirty | 2026-12-05T11:30:47Z | FAILED | 183 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261205T113047Z-ce5df9c-dirty/report.md) |
| 20261205T090700Z-eb0925f-dirty | 2026-12-05T09:07:00Z | FAILED | 183 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261205T090700Z-eb0925f-dirty/report.md) |
| 20261204T232454Z-30aa4d2-dirty | 2026-12-04T23:24:54Z | FAILED | 166 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261204T232454Z-30aa4d2-dirty/report.md) |
| 20261204T230733Z-30aa4d2-dirty | 2026-12-04T23:07:33Z | FAILED | 165 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261204T230733Z-30aa4d2-dirty/report.md) |
| 20261204T230237Z-30aa4d2-dirty | 2026-12-04T23:02:37Z | FAILED | 163 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261204T230237Z-30aa4d2-dirty/report.md) |
| 20261204T144754Z-312bf92-dirty | 2026-12-04T14:47:54Z | FAILED | 130 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261204T144754Z-312bf92-dirty/report.md) |
| 20261204T140037Z-312bf92-dirty | 2026-12-04T14:00:37Z | FAILED | 130 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261204T140037Z-312bf92-dirty/report.md) |
| 20261204T134640Z-312bf92-dirty | 2026-12-04T13:46:40Z | FAILED | 130 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261204T134640Z-312bf92-dirty/report.md) |
| 20261204T132232Z-822ea3c-dirty | 2026-12-04T13:22:32Z | FAILED | 130 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261204T132232Z-822ea3c-dirty/report.md) |
| 20261203T174223Z-ce19c0f-dirty | 2026-12-03T17:42:23Z | FAILED | 130 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261203T174223Z-ce19c0f-dirty/report.md) |
| 20261203T173244Z-ce19c0f-dirty | 2026-12-03T17:32:44Z | FAILED | 129 | 2 | 0 | 1 | 0 | [Report](../reports/runs/20261203T173244Z-ce19c0f-dirty/report.md) |
| 20261203T170426Z-cb26b2a-dirty | 2026-12-03T17:04:26Z | FAILED | 121 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261203T170426Z-cb26b2a-dirty/report.md) |
| 20261203T165725Z-cb26b2a-dirty | 2026-12-03T16:57:25Z | FAILED | 115 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261203T165725Z-cb26b2a-dirty/report.md) |
| 20261203T164549Z-01d32cf-dirty | 2026-12-03T16:45:50Z | FAILED | 110 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261203T164549Z-01d32cf-dirty/report.md) |
| 20261203T162106Z-01d32cf-dirty | 2026-12-03T16:21:06Z | FAILED | 103 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261203T162106Z-01d32cf-dirty/report.md) |
| 20261203T153944Z-af02e1d-dirty | 2026-12-03T15:39:44Z | FAILED | 98 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261203T153944Z-af02e1d-dirty/report.md) |
| 20261203T151318Z-af02e1d-dirty | 2026-12-03T15:13:18Z | FAILED | 98 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261203T151318Z-af02e1d-dirty/report.md) |
| 20261203T120518Z-21590bf-dirty | 2026-12-03T12:05:18Z | FAILED | 98 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261203T120518Z-21590bf-dirty/report.md) |
| 20261203T112322Z-21590bf-dirty | 2026-12-03T11:23:22Z | FAILED | 98 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261203T112322Z-21590bf-dirty/report.md) |
| 20261203T083950Z-21590bf-dirty | 2026-12-03T08:39:50Z | FAILED | 98 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261203T083950Z-21590bf-dirty/report.md) |
| 20261202T193213Z-5d12d42-dirty | 2026-12-02T19:32:13Z | FAILED | 98 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261202T193213Z-5d12d42-dirty/report.md) |
| 20261202T185353Z-5d12d42-dirty-2 | 2026-12-02T18:53:53Z | FAILED | 98 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261202T185353Z-5d12d42-dirty-2/report.md) |
| 20261202T175230Z-937d033-dirty-2 | 2026-12-02T17:52:30Z | FAILED | 77 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261202T175230Z-937d033-dirty-2/report.md) |
| 20261202T171550Z-937d033-dirty-2 | 2026-12-02T17:15:50Z | FAILED | 77 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261202T171550Z-937d033-dirty-2/report.md) |
| 20261202T164059Z-937d033-dirty | 2026-12-02T16:40:59Z | FAILED | 66 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261202T164059Z-937d033-dirty/report.md) |
| 20261202T161141Z-937d033-dirty | 2026-12-02T16:11:41Z | FAILED | 66 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261202T161141Z-937d033-dirty/report.md) |
| 20261126T162322Z-9ae1996-dirty | 2026-11-26T16:23:22Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261126T162322Z-9ae1996-dirty/report.md) |
| 20261126T160042Z-9ae1996-dirty | 2026-11-26T16:00:42Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261126T160042Z-9ae1996-dirty/report.md) |
| 20261126T151527Z-9ae1996-dirty | 2026-11-26T15:15:27Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261126T151527Z-9ae1996-dirty/report.md) |
| 20261126T130102Z-9ae1996-dirty | 2026-11-26T13:01:02Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261126T130102Z-9ae1996-dirty/report.md) |
| 20261120T085755Z-69b0e25-dirty | 2026-11-20T08:57:55Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261120T085755Z-69b0e25-dirty/report.md) |
| 20261105T131231Z-ce3d7f0-dirty | 2026-11-05T13:12:31Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261105T131231Z-ce3d7f0-dirty/report.md) |
| 20261105T121109Z-ce3d7f0-dirty | 2026-11-05T12:11:09Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261105T121109Z-ce3d7f0-dirty/report.md) |
| 20261104T133940Z-4e7098d-dirty | 2026-11-04T13:39:40Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261104T133940Z-4e7098d-dirty/report.md) |
| 20261104T133442Z-4e7098d-dirty-2 | 2026-11-04T13:34:42Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261104T133442Z-4e7098d-dirty-2/report.md) |
| 20261104T131724Z-4e7098d-dirty | 2026-11-04T13:17:24Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261104T131724Z-4e7098d-dirty/report.md) |
| 20261101T181925Z-c27e5eb-dirty | 2026-11-01T18:19:25Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261101T181925Z-c27e5eb-dirty/report.md) |
| 20261031T085849Z-b374a9f-dirty | 2026-10-31T08:58:49Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261031T085849Z-b374a9f-dirty/report.md) |
| 20261030T185502Z-3f9e2ee-dirty | 2026-10-30T18:55:02Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261030T185502Z-3f9e2ee-dirty/report.md) |
| 20261030T185045Z-3f9e2ee-dirty | 2026-10-30T18:50:45Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261030T185045Z-3f9e2ee-dirty/report.md) |
| 20261030T184911Z-3f9e2ee-dirty | 2026-10-30T18:49:11Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261030T184911Z-3f9e2ee-dirty/report.md) |
| 20261027T175027Z-1f8c0fb-dirty | 2026-10-27T17:50:27Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261027T175027Z-1f8c0fb-dirty/report.md) |
| 20261027T160636Z-1f8c0fb-dirty | 2026-10-27T16:06:36Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261027T160636Z-1f8c0fb-dirty/report.md) |
| 20261025T175133Z-1f8c0fb-dirty | 2026-10-25T17:51:33Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261025T175133Z-1f8c0fb-dirty/report.md) |
| 20261025T170334Z-7c47925-dirty | 2026-10-25T17:03:34Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261025T170334Z-7c47925-dirty/report.md) |
| 20261025T165632Z-7c47925-dirty | 2026-10-25T16:56:32Z | FAILED | 43 | 1 | 0 | 1 | 0 | [Report](../reports/runs/20261025T165632Z-7c47925-dirty/report.md) |

## Scope & Limitations
- **In scope**: `editor/Ironica/code_editor.py` — loading, saving, dirty state, encoding fallback, read-only handling
- **In scope**: `editor/Ironica/tab_editor.py` — tab lifecycle, dedup, close interceptors, fallback/binary editors
- **In scope**: `editor/Ironica/api.py` — EditorAPI facade: clipboard, history, structure, existing navigation methods, folding, file ops
- **In scope**: `editor/widgets/QDreamTabEditor.py` — dirty/read-only tab indicators
- **In scope**: `editor/base/user/whats_new.py` — Welcome tab (`test_welcome_page_theme.py`): colours
  taken from the active IDE theme, `apply_theme` re-theming, quick actions, release-notes loading,
  single Welcome tab from the menu; `editor/utils/theme.py` `extract_rule_value`
- **In scope**: `editor/Ironica/code_editor.py` highlighter API (`test_highlighting_api.py`): module
  highlighter slot/alpha, character-column ranges, ranges following edits and retheme, span queries, clearing
- **In scope**: `editor/Ironica/utils/quick_access_widget.py` (`test_quick_access_widget.py`): strip placement
  in the viewport's top-right corner, resize tracking, icon-only buttons, collapse when no button is visible
- **In scope**: scroll path (`test_scroll_performance.py`): colour-swatch lines scanned once until the text
  changes (swatches still added/removed), minimap per-line bar cache and batched painting
- **In scope**: `editor/utils/toast_manager/toast_manager.py`, `editor/utils/notifications/` (`test_notification_theme.py`):
  theme-derived toast/card colours, theme diagnostic severity colours, non-compounding error tint, theme switch,
  toast sizing at its fixed width, hover pausing auto-dismiss
- **In scope**: minimap toggle in the editor's quick-access strip (`test_minimap_quick_access.py`): no tab-corner
  toggle, one click toggles every tab, buttons stay in sync, new tabs inherit the hidden state
- **In scope**: `editor/analysis/diagnostic_store.py` — dirty/clean merge policy, live revision ordering
- **In scope**: `editor/utils/git_control/status_service.py` — dirty-state scan requests (mocked boundary)
- **Out of scope**: Visual syntax highlighting, minimap rendering, ghost-text folding, language providers
- **Known limitations**: Qt/Scintilla runs on the offscreen platform; no pixel/screenshot assertions
- **Contract gap closed (2026-12-15)**: `EditorAPI.set_language()` applies a registered language through `CodeEditor.apply_visual_language` and rejects unknown identifiers
- **Manual verification needed**: Minimap rendering, syntax highlighting visuals, theme appearance

## Failure Reproduction
To reproduce failures from this run:
```bash
./tests/run_tests.sh --suite editor
```

Or directly with pytest:
```bash
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m pytest tests/editor_test/ -p no:cacheprovider -q
```
