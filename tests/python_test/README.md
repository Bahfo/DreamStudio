# Python Plugin Test Suite

## Overview
Comprehensive coverage for the Python language plugin: domain models, interfaces, cache policy, provider hover/navigation/completion surfaces, real and scripted Jedi behaviour, outline parsing, semantic highlighting, folding, diagnostics, completions, plugin registration, analysis-server dispatch, and the whole-document analysis manager. Includes timing-only performance coverage for Python files larger than 10,000 lines.

## Latest Run

- **Run ID**: 20261216T215140Z-9af8c72-dirty
- **Timestamp**: 2026-12-16T21:51:40Z
- **Verdict**: PASSED
- **Passed**: 704 | **Failed**: 0 | **Errors**: 0 | **Skipped**: 0 | **Blocked**: 0
- [Report](../reports/runs/20261216T215140Z-9af8c72-dirty/report.md)

### Note (2026-12-16)
The 8 collection errors recorded from 2026-11-20 on were stale imports of the pre-rename
`tests.python_plugin_test` package in 8 test modules; they now import `tests.python_test`.
Once collected, `test_performance_10k_lines.py` failed 2 tests on a fold count written before
Python folding gained `block` regions (`for`/`if`/`with`...); the expected count now includes
the 2 blocks per generated method and asserts their number exactly. Earlier records are kept.

## Historical Runs

| Run ID | Timestamp | Verdict | Passed | Failed | Errors | Skipped | Blocked | Report |
|--------|-----------|---------|--------|--------|--------|---------|---------|--------|
| 20261216T215140Z-9af8c72-dirty | 2026-12-16T21:51:40Z | PASSED | 704 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261216T215140Z-9af8c72-dirty/report.md) |
| 20261216T213814Z-9af8c72-dirty | 2026-12-16T21:38:14Z | FAILED | 702 | 2 | 0 | 0 | 0 | [Report](../reports/runs/20261216T213814Z-9af8c72-dirty/report.md) |
| 20261216T212745Z-9af8c72-dirty | 2026-12-16T21:27:45Z | FAILED | 700 | 3 | 0 | 0 | 0 | [Report](../reports/runs/20261216T212745Z-9af8c72-dirty/report.md) |
| 20261216T212725Z-9af8c72-dirty | 2026-12-16T21:27:25Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261216T212725Z-9af8c72-dirty/report.md) |
| 20261215T214752Z-caf04b5-dirty | 2026-12-15T21:47:52Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261215T214752Z-caf04b5-dirty/report.md) |
| 20261215T212905Z-caf04b5-dirty | 2026-12-15T21:29:05Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261215T212905Z-caf04b5-dirty/report.md) |
| 20261215T173243Z-dfe222d-dirty | 2026-12-15T17:32:43Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261215T173243Z-dfe222d-dirty/report.md) |
| 20261214T223327Z-7696795-dirty | 2026-12-14T22:33:27Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261214T223327Z-7696795-dirty/report.md) |
| 20261214T220042Z-7696795-dirty | 2026-12-14T22:00:42Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261214T220042Z-7696795-dirty/report.md) |
| 20261213T194536Z-a31518a-dirty | 2026-12-13T19:45:36Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261213T194536Z-a31518a-dirty/report.md) |
| 20261212T205226Z-a31518a-dirty | 2026-12-12T20:52:26Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261212T205226Z-a31518a-dirty/report.md) |
| 20261212T200437Z-2a7e68e-dirty | 2026-12-12T20:04:37Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261212T200437Z-2a7e68e-dirty/report.md) |
| 20261211T164359Z-2a7e68e-dirty | 2026-12-11T16:43:59Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261211T164359Z-2a7e68e-dirty/report.md) |
| 20261211T164354Z-2a7e68e-dirty | 2026-12-11T16:43:54Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261211T164354Z-2a7e68e-dirty/report.md) |
| 20261205T113139Z-ce5df9c-dirty | 2026-12-05T11:31:39Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261205T113139Z-ce5df9c-dirty/report.md) |
| 20261204T232454Z-30aa4d2-dirty | 2026-12-04T23:24:54Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261204T232454Z-30aa4d2-dirty/report.md) |
| 20261204T230733Z-30aa4d2-dirty | 2026-12-04T23:07:33Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261204T230733Z-30aa4d2-dirty/report.md) |
| 20261204T230237Z-30aa4d2-dirty | 2026-12-04T23:02:37Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261204T230237Z-30aa4d2-dirty/report.md) |
| 20261203T153937Z-af02e1d-dirty | 2026-12-03T15:39:37Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261203T153937Z-af02e1d-dirty/report.md) |
| 20261203T083950Z-21590bf-dirty | 2026-12-03T08:39:50Z | INTERRUPTED | 0 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261203T083950Z-21590bf-dirty/report.md) |
| 20261126T162322Z-9ae1996-dirty | 2026-11-26T16:23:22Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261126T162322Z-9ae1996-dirty/report.md) |
| 20261126T160042Z-9ae1996-dirty | 2026-11-26T16:00:42Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261126T160042Z-9ae1996-dirty/report.md) |
| 20261126T151527Z-9ae1996-dirty | 2026-11-26T15:15:27Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261126T151527Z-9ae1996-dirty/report.md) |
| 20261120T085847Z-69b0e25-dirty | 2026-11-20T08:58:47Z | INFRASTRUCTURE ERROR | 0 | 0 | 8 | 0 | 0 | [Report](../reports/runs/20261120T085847Z-69b0e25-dirty/report.md) |
| 20261104T133442Z-4e7098d-dirty | 2026-11-04T13:34:42Z | PASSED | 591 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261104T133442Z-4e7098d-dirty/report.md) |
| 20261104T131747Z-4e7098d-dirty | 2026-11-04T13:17:47Z | INTERRUPTED | 0 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261104T131747Z-4e7098d-dirty/report.md) |
| 20261101T181925Z-c27e5eb-dirty | 2026-11-01T18:19:25Z | PASSED | 591 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261101T181925Z-c27e5eb-dirty/report.md) |
| 20261027T175027Z-1f8c0fb-dirty | 2026-10-27T17:50:27Z | PASSED | 591 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261027T175027Z-1f8c0fb-dirty/report.md) |
| 20261027T172526Z-1f8c0fb-dirty | 2026-10-27T17:25:26Z | PASSED | 591 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261027T172526Z-1f8c0fb-dirty/report.md) |
| 20261027T171422Z-1f8c0fb-dirty | 2026-10-27T17:14:22Z | PASSED | 591 | 0 | 0 | 0 | 0 | [Report](../reports/runs/20261027T171422Z-1f8c0fb-dirty/report.md) |

## Scope & Limitations

### In scope
- `editor/Ironica/plugins/python/domain_models.py` — context, hover, definition, reference, and completion models
- `editor/Ironica/plugins/python/interfaces.py` — adapter/provider/service contracts
- `editor/Ironica/plugins/python/cache.py` — key construction, eviction order, hit/miss policy, zero/negative capacity
- `editor/Ironica/plugins/python/provider.py` — hover hints/display, go-to-definition, completions, formatting, folding/outline delegation, manager factories
- `editor/Ironica/plugins/python/jedi_adapter.py` — script/project resolution, hover/definition/completion mapping, fallbacks, real Jedi integration
- `editor/Ironica/plugins/python/package_scanner.py` — import extraction, highlighting of imports `pip list --outdated` reports (fed to the cache, pip never runs), update card text, Dismiss, `pip install --upgrade` command, quick-access on/off per file, update card winning over diagnostic hover, highlights refreshed after an update (stand-in pip script really executed), stale `pip list` runs ignored, unchanged rescans not repainted
- `editor/Ironica/plugins/python/outline_parser.py` — imports, assignments, classes, methods, decorators, signatures, positions, encodings, and the O(file size) segment regression
- `editor/Ironica/plugins/python/semantic_highlights.py` — lexical tokens, AST overlays, syntax fallback, byte offsets, exclusions, dedupe, cache/theme lifecycle
- `editor/Ironica/plugins/python/folding.py` — function/class/import regions, decorators, strings, indentation, import labels
- `editor/Ironica/plugins/python/jedi_worker.py` — syntax diagnostics, span merging, diagnostics/completions managers, workers, fallbacks, shutdown
- `editor/Ironica/plugins/registration.py` — legacy bundled Python plugin discovery, factory import, outline registration
- `editor/Ironica/analysis_server.py` — diagnostics/completions/analysis request handlers and workspace path handling
- `editor/Ironica/analysis_worker.py` — in-process analysis, remote bridge payloads, manager result application/cleanup
- Large-file performance (>10,000 lines) for outline, semantic highlights, folding, syntax diagnostics, analysis-server requests, real Jedi hover/definition/completions, and the definition cache

### Out of scope
- Launching the real analysis subprocess and exercising OS-level framing/transport
- Editor widget rendering beyond minimal Qt/editor doubles (tooltip painting, theme appearance)
- Cross-file Jedi indexing and third-party package resolution
- C/C++ and CMake plugin behaviour
- Subjective UI/UX judgements and screenshot comparison

### Known limitations recorded by this suite
- `PythonContext` is documented as immutable but is not a frozen dataclass
- `LanguageCache.set()` deliberately does not overwrite an existing key
- A Jedi `help` exception aborts hover instead of falling back to `infer`
- Folded multiline decorators and parenthesised imports are not detected as fold starts
- Syntax diagnostics are capped at `_MAX_DIAGNOSTICS` entries
- Real Jedi results are version-sensitive (suite runs against Jedi 0.20.0)

### Performance reporting
- Timings are wall-clock samples collected by the suite-local `timing_recorder`
- The terminal summary prints run count, median, minimum, and maximum milliseconds
- **No pass/fail threshold is asserted on elapsed time**; correctness assertions remain independent of timing

### Manual verification needed
- Tooltip/flyout rendering and theme colours in a real editor
- Behaviour of the real analysis subprocess under memory pressure
- Cross-file navigation inside a real project workspace

## Failure Reproduction
To reproduce failures from this run:
```bash
./tests/run_tests.sh --suite python
```

Or directly with pytest:
```bash
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m pytest tests/python_test/ -p no:cacheprovider -q
```

To run only the large-file performance measurements:
```bash
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m pytest tests/python_test/test_performance_10k_lines.py -p no:cacheprovider -q -m performance
```
