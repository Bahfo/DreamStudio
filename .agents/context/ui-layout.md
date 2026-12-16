# UI Layout — DreamStudio IDE

> **Purpose**: the widget tree, who owns what, how to add a panel/button/menu/theme, and the rules that keep the chrome consistent.

---

## 1. The Widget Tree

```
DreamStudio (QMainWindow, frameless)                        ui_build.py:19
├── central_widget (QWidget)
│   └── main_layout (QVBoxLayout, margins 0, spacing 0)
│       ├── [0] title_bar     DreamStudioTitleBar (QWidget)  editor/base/titleBar.py:11
│       ├── [1] options_menu  OptionsMenu (QFrame)           editor/base/optionsBar.py:12
│       ├── body_layout (QHBoxLayout, margins 0, spacing 0)
│       │   ├── left_sidebar   VerticalSidebar (QFrame)      editor/base/verticalBar.py:6
│       │   ├── hero_window    WorkspaceContainer (QWidget)  editor/workspace_container.py:28
│       │   └── right_sidebar  VerticalSidebar (QFrame)
│       └── [2] status_bar    StatusBar (QFrame)              editor/base/statusBar.py:53
└── (no QMainWindow docks, menus, or toolbars — everything is custom)
```

> The window is `Qt.WindowType.FramelessWindowHint` (`ui_build.py:32`). The custom title bar **is** the window chrome: it implements `mousePressEvent` / `mouseMoveEvent` / `mouseReleaseEvent` for dragging and `mouseDoubleClickEvent` for maximize.

---

## 2. `WorkspaceContainer` — the Hero

`editor/workspace_container.py:28`. This is the panel registry and the splitter owner.

```
WorkspaceContainer
└── _base_layout (QHBoxLayout)
    └── _main_vertical_splitter (QSplitter, Vertical)
        ├── [0] _top_horizontal_splitter (QSplitter, Horizontal)
        │   ├── [0] _left_utils_manager   (UtilityTabManager)   min width 250
        │   ├── [1] _text_editor_center   (EditorContainer)     min width 300, stretch 1
        │   └── [2] _right_utils_manager  (UtilityTabManager)   min width 250
        └── [1] _lower_widget (UtilsContainer)
```

### 2.1 Panel registration table (`workspace_container.py:81-148`)

| Panel id | Widget | Side | Splitter idx | Default width | Default state |
|---|---|---|---|---|---|
| `solution_explorer` | `SolutionExplorer` (`editor/utils/explorer/explorer.py`) | left | 0 | 220 | **visible** (activated at line 162) |
| `source_control` | `GitVersionControl` (`editor/utils/git_control/source_control.py`) | left | 0 | 220 | hidden |
| `file_outline` | `TreeOutline` (`editor/utils/file_properties/tree_outline.py`) | left | 0 | 220 | hidden |
| `properties` | `PropertiesExplorer` (`editor/utils/properties/properties.py`) | right | 2 | 220 | **visible** (activated at line 163) |
| `todo_search` | `TODOSearch` (`editor/utils/tools/todo_search.py`) | right | 2 | 220 | hidden |
| `server_explorer` | `ServerExplorer` (`editor/utils/server_explorer/server_explorer.py`) | right | 2 | 220 | hidden |
| `notifications` | `NotificationsPanel` (`editor/utils/notifications/notifications_panel.py`) | right | 2 | 220 | hidden |
| `ether_ai` | `EtherAI` (`editor/utils/etherAI/etherAI.py`) | right | 2 | 450 | hidden |
| `run_debug` | `PlaceholderPanel` (`editor/utils/placeholders/placeholder_panels.py`) | left | 0 | 220 | hidden |
| `extensions` | `PlaceholderPanel` | left | 0 | 220 | hidden |
| `databases` | `PlaceholderPanel` | right | 2 | 220 | hidden |
| `devices` | `PlaceholderPanel` | right | 2 | 220 | hidden |
| `unit_tests` | `PlaceholderPanel` | right | 2 | 220 | hidden |

> `PlaceholderPanel` / `PlaceholderDockPanel` are empty tool windows (chrome only) for features that
> are not implemented yet. Replace the widget at registration when the real panel lands.

Registration is done with `VerticalMenusAPI.register_panel(panel_id, widget, manager, side, splitter=..., splitter_index=..., default_width=...)` (`editor/api/vertical_menus_api.py`).

Immediately after `register_panel`, `WorkspaceContainer` calls `widget.set_registration_info(panel_id, manager, side, splitter, splitter_index, width, api)` on every `PanelShell` subclass. That call is what gives each panel the coordinates it needs to float and to dock back into its original slot — a panel without it cannot float.

### 2.2 `UtilityTabManager` — the side stacks

`editor/utils/utils_tabmanager.py`. Each side has **one** `UtilityTabManager` holding a stack of panels as tabs. It emits:

- `panel_changed(str)` — the active panel on that side changed
- `panel_close_requested(str)` — the user closed a panel tab

On close, `WorkspaceContainer` deactivates the panel through the API (`workspace_container.py:150-153`).

### 2.3 `EditorContainer` — the center

`editor/Ironica/ui_build.py:44`. A `QStackedWidget` with two pages:

```
EditorContainer
└── _stack (QStackedWidget)
    ├── [0] QuickStartMenu   (editor/base/user/quickStartMenu.py)  ← shown when 0 tabs
    └── [1] DreamTabbedEditor (editor/Ironica/tab_editor.py:28)    ← shown when ≥1 tab
```

`_sync_view()` (`ui_build.py:71`) flips between them based on `tab count`. `self.methods` is a thin adapter (`_EditorMethods`) exposing `open_new_tab`, `open_file`, `save_current`, `save_all`, `current_editor` to the toolbar.

### 2.4 `UtilsContainer` — the bottom dock

`editor/Ironica/ui_build.py:121`.

```
UtilsContainer
└── _stack (QStackedWidget)
    ├── [0] terminal_window   TerminalPanel        (editor/terminal/api.py → Emulator/terminal_ui.py:332)
    ├── [1] problems_window   ProblemsWidget       (editor/debugger/problems/widget.py)
    ├── [2] code_push_window  PlaceholderDockPanel (editor/utils/placeholders/placeholder_panels.py)
    └── [3] quality_window    PlaceholderDockPanel ("Code Quality Insights")
```

`EditorAPI._toggle_code_push` / `_toggle_code_quality` toggle pages 2 and 3; their close buttons hide
the dock like the terminal's.

The Problems header reads, left to right: summary label, **name** filter (`_name_filter_edit`, 150 ms debounce;
matches file name, message and code), a stretch, then five icon-only, checkable **severity** buttons
(`_severity_buttons`: Problems, Warnings, Checks, Typos & Hints, All — exclusive; a mixed set chosen from the
status bar checks none). The **language** filter is the pair of checkable side-panel toggles `python_filter` /
`cpp_filter` (clicking the checked one clears the filter; tooltips carry per-language counts); `OTHER_LANGUAGE`
remains reachable through `set_language_filter`. File rows use the explorer's `DreamStudioIconProvider` icons.
Toggle colours are the `QToolButton[problemsToggle="true"]` rules in each theme. Every render path (`_rebuild`,
`_refresh_file_group`) goes through `ProblemsWidget._passes_filters`.

Below the header: the side tool strip (`QFrame#ProblemsSideBar`, rescan/expand/collapse/clear, a rule, then the
language toggles) and `QSplitter#ProblemsSplitter` holding the tree stack and the always-visible message pane
(`details.ProblemDetailsView`, `details_view()`), balanced to half each on the first layout (`balance_split()`) and
not collapsible. Clicking (or moving the current row onto) a problem shows its message in the severity colour, then
`path:line:column` and `code · source` muted; a file row lists its diagnostics. The pane's right strip has Soft-Wrap
(on by default) and Scroll to the End toggles. Tree rows have no tooltips (`tree_widget.ProblemsTree` swallows
`ToolTip` events); file rows draw their workspace-relative folder after the name through
`editor/widgets/QSecondaryTextDelegate.py` (`ROLE_SECONDARY` = `UserRole + 64`). Theme colours: `qproperty-secondaryColor`
on `QTreeWidget#ProblemsTree`, `qproperty-mutedColor` on `QFrame#ProblemsDetails`, the rest in the
`/* @problems-panel */` block of each theme.

Activating a problem opens its file and calls `CodeEditor.show_error_message(..., severity=, code=, source=)`; the
card (`editor/widgets/QErrorMessage.py`) is a flat lift of the editor surface with the severity icon and message on
top and a footer naming the severity (tinted), the rule code and the source. Its public API (`set_message`,
`set_severity`, `set_details`, `fitted_size`, `set_arrow_up`, `set_arrow_x_position`, `style_colors`) is stable.

`editor/debugger/problems/` modules: `constants` (groups, icons, filter buttons, timings), `classify` (pure
helpers), `workers` (QThreads), `details` (message pane), `tree_widget` (tree), and the `ProblemsWidget` mixins `filters`, `tree_view`, `scanning`, `live`,
`painting`, composed in `widget`. Import from the package: `from editor.debugger.problems import ProblemsWidget`.

> **Load-bearing coupling:** `EditorAPI._toggle_lower_panel` (`editor/api/editor_api.py:23`) reaches directly into `container._stack` to switch between the terminal and the Problems panel. There is no public API for this. If you restructure `UtilsContainer._stack`, the toggle silently breaks.

`TerminalPanel.close_requested` is wired to `UtilsContainer._hide_show_terminal`, which hides the whole lower widget and collapses the vertical splitter to `[1, 0]`.

The terminal panel's OUTPUT tab (`OutputWidget`) routes messages per source (`DreamStudio Engine`, `Build`, `Run`, `Debug`) and keeps the last 50 lines of each route in a temporary saveholder. IDE `logging` records are bridged into `DreamStudio Engine` by `OutputsWidget/log_bridge.py`; debugger session signals are appended to `Debug` by `EditorAPI._append_debug_output`, which also reveals the dock and switches to `TAB_OUTPUT` before appending.

The system terminal tab (`TerminalWorkspace` → `TerminalDisplay`) is a read-only view of the shell output: it never edits its own buffer. Full screen applications (GNU nano, FastFetch, `htop`, …) are supported through the alternate screen buffer (`DECSET 1049`), mouse reporting, bracketed paste and DEC charset designation, all implemented in `Emulator/screen_model.py`. Text selection uses absolute screen coordinates so it stays attached to the selected characters while new output arrives or the viewport scrolls. Every keystroke is forwarded to the shell, which owns the input line — the emulator itself never edits its buffer. The PromptX tab (`TerminalEdit`, a `QPlainTextEdit`) is the surface where the read-only rule applies: text before `PromptXTerminalWidget._input_pos` (the console output) cannot be changed by typing, backspace, delete, paste or drop, while text selection works everywhere and the caret may still be moved freely.

### 2.5 Panel float / dock

Every `PanelShell` header carries a **float button** (`PanelUndockButton`, icon `🗖`). Pressing it detaches the panel into a standalone top-level window; pressing it again — or closing that window — docks the panel back into **the exact slot it was registered in**. There is no drag-to-dock: a panel can only ever be in its original side stack.

| Aspect | Behaviour |
|---|---|
| Float window | `QFrame` with object name `FloatingPanelFrame`, `Qt.WindowType.Window`, parented to the IDE's top-level widget so the global QSS keeps cascading into it. |
| What moves | Only `PanelShell._frame` (header + body) is reparented. The `PanelShell` widget itself stays in the side stack, so the stack index never changes. |
| Tab state | The side tab is hidden while floating and restored on dock. |
| Button | Icon and tooltip flip between `🗖` / "Float Tool Window" and `🗗` / "Dock Tool Window". |
| Signals | `PanelShell.float_requested(bool)` — `True` on float, `False` on dock. |
| Public API | `PanelShell.is_floating` (property), `PanelShell.toggle_float()`, `PanelShell.set_registration_info(...)`. |
| Window-manager close | Caught by `PanelShell.eventFilter` → the panel is docked back instead of being lost. |
| Header close (`✕`) | Docks the panel first, then emits `close_requested`, so a floating panel is never orphaned. |
| API interaction | `VerticalMenusAPI.activate_panel` raises the floating window instead of switching the docked stack; `deactivate_panel` docks the panel back before hiding its tab. |

---

## 3. The Bars

### 3.1 Title bar — `DreamStudioTitleBar` (`editor/base/titleBar.py:11`)

- Loads the menu structure from `editor/base/json/menus.json` via `load_menus_from_json` (line 157) → `setup_menus` (166) → `_build_menu_items` (179).
- Window controls: minimize / maximize / close, built by `_build_control_button` (149).
- Drag handling: `mousePressEvent` (377) / `mouseMoveEvent` (383) / `mouseReleaseEvent` (403) with a `QEventFilter` (422) installed on the application.
- Gradient painting: `paintEvent` (428) + `_title_bar_base_color` (444) + `_title_bar_gradient_end` (473).
- **Action state sync**: `_update_menu_state(has_tabs)` (227) → `refresh_action_states()` (236) → `_editor_action_flags()` (248) enables/disables menu items based on the active editor. `_bind_selection_tracking` (302) listens for selection changes so copy/cut enable correctly.

### 3.2 Options bar (toolbar) — `OptionsMenu` (`editor/base/optionsBar.py:12`)

Built from `editor/base/json/optionbar.json`. Supports these entry ids:

| `id` | Meaning | Extra keys |
|---|---|---|
| `btn` | Push button | `icon_path`, `tooltip`, `size`, `icon_size`, `text`, `callback` |
| `sep` | Separator | — |
| `menu` | Dropdown button | `text`, `icon_path`, `size`, `options[]` (each with `text`, `icon_path`, `callback`) |
| `stretch` | Expanding spacer | — |
| `frame` | Empty frame | — |

`callback` is a **string**: the name of a method on the main window (`"_toggle_file_explorer"`, `"_run_current_file"`, …). A `callback` of `false` means "not wired yet".

### 3.3 Left / right sidebars — `VerticalSidebar` (`editor/base/verticalBar.py:6`)

Same JSON schema as the options bar, but vertical. Files: `editor/base/json/leftbar.json`, `editor/base/json/rightbar.json`.

Left bar buttons (top → bottom):

| Button | Callback | Target panel |
|---|---|---|
| Solution Explorer | `_toggle_file_explorer` | `solution_explorer` |
| Search Files | `_toggle_search_widget` | (bottom dock / search) |
| Version Control | `_toggle_git_source_control` | `source_control` |
| Run and Debug | `_toggle_run_debug` | `run_debug` (placeholder) |
| Outline | `_toggle_outline` | `file_outline` |
| Plugins and Extensions | `_toggle_extensions` | `extensions` (placeholder) |
| *(stretch)* | — | — |
| Code Quality Insights | `_toggle_code_quality` | bottom dock `quality_window` (placeholder) |
| CodePush | `_toggle_code_push` | bottom dock `code_push_window` (placeholder) |
| Toggle Terminal | `_toggle_terminal` | bottom dock |
| Python Interpreter Shell | `_toggle_python_console` | `terminal/PythonConsole` |
| Settings | `false` | not wired |

Right bar buttons: **Toggle Properties** (`_toggle_properties`), **TODOs Search** (`_toggle_todo_search`),
**Server Explorer** (`_toggle_server_explorer`), and the placeholders **Databases** (`_toggle_databases`),
**Devices and Virtual Machines** (`_toggle_devices`), **Unit Testing** (`_toggle_unit_tests`).

### 3.4 Status bar — `StatusBar` (`editor/base/statusBar.py:53`)

| Region | API |
|---|---|
| Bootstrap progress | `set_bootstrap_status(step, message)` (209), `set_bootstrap_finished(success)` (224), `show_bootstrap_details()` (244), `clear_bootstrap_log()` (262), `bootstrap_done(bool)` signal (54) |
| Problem counters | `set_problem_counts(errors, warnings, checks)` (427) |
| Diagnostics menu | `build_diagnostics_menu` (350), `_set_group_shown` (392), `_set_group_underlined` (397), `_reset_display_options` (422) |
| Workspace / git | `set_workspace(directory)` (446), `get_branch()` (455), `get_repo_name()` (473), `show_branches_menu()` (489), `handle_branch_switch(branch)` (542) |
| Native terminal | `terminalWindow` button → `EditorAPI._open_native_terminal` (`editor/api/editor_api.py:88`) → `editor/utils/terminal/native_terminal.py`; falls back to the built-in terminal dock when no native emulator is installed |
| Attachments | `attach_problems_panel(panel)` (276), `attach_cpp_indexer(indexer)` (298) |
| Debug styling | `set_debug_background()` (265), `reset_background()` (272) |

---

## 4. Menus — `editor/base/json/menus.json`

Top-level keys are menu names: **File, Edit, View, Tools, Code, Run, Marketplace, Help**.

Each entry:

```json
{ "text": "Save Current File", "icon": "assets/menus/save.png", "action": "set_save_current_file" }
```

- `null` entries are **separators**.
- The action key here is **`action`** (not `callback` as in the bars) and maps to a `set_<name>` method on the window.
- Counts: File 19, Edit 18, View 9, Tools 27, Code 26, Run 20, Marketplace 8, Help 6.

> The `action` vs `callback` naming split is a known inconsistency — keep using whichever the file you are editing already uses.

### 4.1 Keyboard shortcuts — `editor/base/json/shortcuts.json`

Every key binding lives in one catalogue, loaded and validated by `editor/utils/shortcuts/registry.py`
(`get_shortcut_registry()`). Nothing else may hard-code a key.

| Field | Meaning |
|---|---|
| `keys` | Portable `QKeySequence` strings; chords as `"Ctrl+K, Ctrl+S"`. VS Code's default keymap is the reference. |
| `scope` | `global` (main window), `editor` (focused `CodeEditor`), `explorer` (focused explorer tree), `terminal` (integrated terminal). |
| `binding` | `dispatch` → installed by `editor/utils/shortcuts/manager.py`; `builtin` → the widget handles the key itself (listed for the reference view and the overlap check). |
| `target` / `action` | `window` → method on `DreamStudio`; `editor` → function in `editor_commands.EDITOR_COMMANDS`; `explorer` → method on `SolutionExplorer`. |
| `requires` | State flags from `titleBar._editor_action_flags()` (plus `not_debug_running` / `not_debug_paused`); unmet → the key does nothing. |
| `terminal` | Global shortcut that still reaches the IDE while the terminal has focus (otherwise the shell keeps the key). |
| `menu_actions` / `context_menu` / `explorer_menu` | Menu items that display these keys (`apply_action_shortcut`, `WidgetShortcut` context so menus never create a second live binding). |

- `ShortcutRegistry.find_conflicts()` must stay empty: two entries overlap when their scopes can be live
  together (`global` overlaps everything), their `requires` are not mutually exclusive, and one key equals
  or is a chord prefix of the other. `tests/shortcuts_test/` enforces this.
- QScintilla binds many keys itself (`Ctrl+L`, `Ctrl+/`, `Ctrl+[`, `Ctrl+Shift+U`, …) and accepts
  `ShortcutOverride` for them; `install_editor_shortcuts` releases every key the catalogue claims.
- `TerminalDisplay.event` accepts `ShortcutOverride` for every key except catalogue entries flagged
  `"terminal": true`, so readline keys (`Ctrl+W`, `Ctrl+R`, `Ctrl+K`, …) keep working in the shell.
- Help > View Shortcuts (`ShortcutsAPI.show_shortcuts`) opens `ShortcutsView`, rendered from the catalogue.

### 4.1a Command palette — `editor/utils/tools/commands_window.py`

`CommandWindow` (a `Qt.Popup` frame parented to the title bar, so theme switches cascade into it) lists
`editor/utils/tools/json/commands_list.json`:

| Key | Meaning |
|---|---|
| `categories` | Ordered `{id, title}` groups shown as headers when the query is empty. |
| `commands[].id` / `title` / `category` / `keywords` | Identity, label, group and extra search terms. |
| `commands[].action` | Method called on the IDE window (the editor API), e.g. `_toggle_file_explorer`. |
| `commands[].target` | Optional dotted path from the window to another owner of `action`. |
| `commands[].args` / `kwargs` | Optional call arguments. |
| `commands[].requires` | Optional capability flag; by default the title bar's `_ACTION_REQUIREMENTS` entry for `action` applies. |

Shortcuts shown next to commands come from the shortcut catalogue (`for_menu_action`). Unavailable
commands are dimmed and refuse to run. Typing ranks matches (title prefix > word start > substring >
id > keyword > category > subsequence). Colours are `qproperty-*` on `CommandList` in each theme.

### 4.2 Find & Replace — `editor/utils/find_replace/`

| File | Role |
|---|---|
| `search_engine.py` | `SearchOptions` → `compile_pattern` (multiline, case/word/regex); `PathFilter` (file include/exclude, **folder** include/exclude, default-ignored folders, `dir/` file excludes); `find_in_text` → `Occurrence(line, column, length, snippet, start)`; `replace_in_text`; `SearchWorker` (QThread, emits `file_matched(key, path, occurrences)` per file and `search_finished(total, files, truncated)`; capped at `MAX_OCCURRENCES`). |
| `results_view.py` | `SearchResultsList` (QListWidget) + `SearchResultDelegate`: file row (type icon, name, relative folder, count badge, collapsible) and occurrence rows (`Ln x, Col y`, line text with the match highlighted, cut with `...` on both sides so the match stays visible). Colours are `qproperty-*` in each theme. Item text stays plain (`name` / `name:line:col - text`). |
| `find_replace.py` | `FindReplace` popup: scope selector (`document`, `open_documents`, `directory` = folder of the active document, `project` = default), live debounced search, inline replacement preview (struck-out match + replacement, `Replace All (N)`), Replace All. |

- Workers never touch widgets: open-document text is collected on the GUI thread and passed in (`SearchRequest.targets` / `overrides`), so searches always see unsaved buffers.
- Replace All follows the scope and filters. Open documents change in their buffer as **one undo step** (a clean open file is written and reloaded so it stays clean); closed files go through `document_io.read_document`/`write_document`, keeping encoding, BOM and line endings; lossy-decoded files are skipped.
- A finished `SearchWorker` is released through `_on_worker_stopped` (reference dropped, then `deleteLater`); never call methods on `searchWorker` after it stopped.

### 4.3 Editor hover features

| Feature | Where | Notes |
|---|---|---|
| Ruler hover | `utils/diagnostics_ruler.py`, `CodeEditor.set_hover_line` | Only a hovered **tick** (within `HOVER_SNAP` px) reports a line; the editor tints it with background marker `MARKER_RULER_HOVER` (9, in no margin mask, added via `SCI_MARKERADD`). |
| Ctrl+hover links | `utils/goto_link.py` (`GotoLinkController`) | Identifier under the pointer (`SCI_POSITIONFROMPOINTCLOSE` + word bounds) is resolved on one daemon thread via the provider's cheap `is_navigable` (C++: active TU only, never the cross-TU search) or else `get_definition_location`. Positive results are cached per edit revision, negatives expire after 2 s, failed lookups (`None`/exception) are retried, never cached; resolvable names get indicator slots 24 (underline) and 25 (link colour, `qproperty-link_color` on `QWidget#CodeEditor`) and a hand cursor. Cleared on Ctrl release, edit, scroll, focus loss. |
| Documentation popup | `utils/hover_document.py`, `utils/documentation_flayout.py` | Provider Markdown is parsed (signature fence, parameter list, returns, Google/reST/NumPy docstring sections) and rendered as a definition block + sections table + footer (kind, Go to Source, Pin, Close); unrecognised bodies fall back to Markdown. Colours are `qproperty-*` on `QFrame#documentationFlyout` plus the theme's syntax palette. |

### 4.3a Popup lifecycle and the editor context menu

- Documentation hover is requested only for code: `HoverController._on_hover_timeout` asks
  `CodeEditor.is_comment_or_string_at(position)` (lexer `_comment_style` / `_string_style`; `#include`
  targets excluded) after diagnostics, so a diagnostic inside a comment still shows its card.
- `editor/base/popup_guard.py::PopupGuard` (installed in `DreamStudio.__init__`) dismisses transient popups
  (Popup / ToolTip / frameless Tool windows, never `FloatingPanelFrame` or dialogs) when the main window is
  minimized, hidden or its surface is no longer exposed (Wayland minimize), and on application deactivation
  (pinned documentation stays then). Editors close their own popups via `CodeEditor.dismiss_transient_popups`.
- Every popup show path calls `window_frame.window_can_show_popups(anchor)` so late timers or worker
  results never re-open a popup over a minimized window.
- `editor/Ironica/right_click.py::RightClickMenu`: Cut/Copy/Paste on top, then submenus Go To, Find, Edit,
  Folding, File, A.I (`_submenus[key]`, object names `EditorContextMenu_<key>`); `_actions` keeps every key.
  Unimplemented items are disabled and a submenu with nothing enabled is disabled.

### 4.4 TODO Search and File Outline

| Panel | Notes |
|---|---|
| TODO Search (`editor/utils/tools/todo_search.py`) | Presentation: 26 px controls, primary `QPushButton#TODOSearchScanButton`, muted status line, `QFrame#TODOSearchResults` (top border) holding `TODOTree` (TODO rows in `qproperty-todoColor`, line numbers/counts/folders in `qproperty-secondaryColor`); classic chrome spacing 6 / inset 8; colours in each theme's `/* @todo-panel */` block. |
| TODO Search scanning | Scans on `_TodoScanThread` (unparented, kept in `_LIVE_THREADS` until finished; `wait_for_scans()` runs on `aboutToQuit`). Results render as a `QTreeWidget#TODOSearchTree`: one bold file row (explorer file-type icon, name, count) with TODO rows (text, line). Toolbar: name filter (file name or TODO text, 150 ms debounce), file-type combo (extensions found, with counts), Refresh (rescans the last root), Expand All, Collapse All. Collapsed files stay collapsed across re-renders. Roots outside the workspace are refused. |
| File Outline (`editor/utils/file_properties/tree_outline.py`) | Parsers come from `provider.get_outline` (Python: `ast`; C/C++: `plugins/cpp/outline_parser.py`, lexical, ~20–80 ms for multi-thousand-line headers). C/C++ kinds: `NAMESPACE`, `CLASS` (detail `class`/`struct`/`union`), `ENUM` + `ENUM_MEMBER`, `FUNCTION`, `METHOD` (in-class or `Type::name`), `VARIABLE`/`CONSTANT`, `TYPE_ALIAS`, `MACRO`. `parse_failed` (unbalanced braces) keeps the last good outline. |

---

## 5. Theming

### 5.1 Two-layer theme system

| Layer | Files | Governs |
|---|---|---|
| **Shell QSS** | `editor/qss/<theme>.qss` | The IDE chrome: window, bars, panels, menus, status bar. |
| **Editor palette JSON** | `editor/Ironica/themes/<theme>.json` | Scintilla syntax colors for the code editor. |

Both layers must exist for a theme to work. The 14 shipped themes are:

`acrylic`, `dark`, `dark_hc`, `davy`, `islands_dark`, `islands_light`, `light`, `light_hc`, `material_dark`, `material_light`, `monokai`, `moses`, `solarized_dark`, `solarized_light`

The 12 classic themes declare `@chrome-style: classic`; `islands_dark` and `islands_light` declare
`@chrome-style: islands` (§5.2a).

Plus shell-only stylesheets: `startup_dark.qss`, `startup_light.qss`, `create_dialog.qss`.

### 5.2 Applying a theme

```
EditorAPI._set_theme_by_name(name)
 └─ ResourceManager.load_theme(name)        # cached; falls back to dark.qss
     └─ _apply_theme_content(qss)
         ├─ _inject_font_family(qss, configured_family)
         ├─ self.setStyleSheet(qss)
         ├─ extract tokens: _qss_bg, _qss_fg, _qss_sel
         ├─ current_theme = "dark" if lightness(bg) < 128 else "light"
         ├─ _apply_custom_theme() → hero.set_theme(bg, fg, sel) + terminal.set_theme(...)
         └─ _retheme_editors() → RethemeEngine.apply_current(window)
```

### 5.2a Chrome styles (`editor/base/chrome_style.py`)

A theme may declare a **chrome style** in a QSS comment. `_apply_theme_content` reads it with
`extract_chrome_style(qss)` and calls `apply_chrome_style(window, style)`, which forwards the style to
every widget exposing `set_chrome_style(style)` (`title_bar`, `left_sidebar`, `right_sidebar`,
`bottom_stripe`, `hero_window` → side stacks, every registered panel, every `DreamStudioIDETabBar`).
A theme without the marker is `modern`; switching themes always re-applies, so every classic change
is undone by a modern theme.

| Style | Declared by | Layout |
|---|---|---|
| `modern` (default) | no marker | Icon sidebars, panel tab rows under each side stack, panel headers with 10 px margins, gradient title bar. |
| `classic` | `/* @chrome-style: classic */` (every shipped theme except the islands pair) | Tool-window layout: captioned side stripes (`StripeButton`, left captions read bottom-to-top, right top-to-bottom), a bottom tool-window stripe (`ToolWindowStripe`, `editor/base/json/bottombar.json`) above the status bar, side-stack tab rows hidden, compact 26 px tool-window headers (`QWidget#PanelHeader`) with a "Hide" button, flush panel bodies, a flat title bar and a 3 px editor-tab underline. |

| `islands` | `/* @chrome-style: islands */` (`islands_dark`, `islands_light`) | The modern layout (every widget other than the title bar and `WorkspaceContainer` treats it as `modern`) drawn as rounded islands on the window frame: a flat title bar, `WorkspaceContainer` margins `ISLAND_MARGINS`, 6 px frame-coloured gaps from `QSplitter#WorkspaceSplitter::handle`, and four `IslandCorner` pieces (`editor/base/islands.py`) per island — left stack, editor area, right stack, bottom dock — styled by `qproperty-frame_color` / `qproperty-radius`. |

Bar JSON keys used by the classic chrome:

| Key | Meaning |
|---|---|
| `label` | Stripe caption (falls back to `tooltip`). |
| `classic_stripe` | `"bottom"` moves the button itself (same widget, same tooltip) into the bottom stripe in the classic chrome; the modern chrome returns it to its declared position. Every left-stripe entry below the stretch uses it. |
| `slot` (bottom bar `id`) | Position in `bottombar.json` that adopts the sidebar button with that `tooltip`; an optional `tracks` applies while it lives there. The bottom stripe reads: Terminal, Problems, Python Console, Quality, CodePush … Settings, Event Log. |
| `tracks` | `"panel:<id>"` keeps the button checked while that side panel is visible; `"dock:<attr>"` (bottom stripe only) while that `UtilsContainer` page is shown. |

> `PanelShell.set_chrome_style` captures each panel's own modern margins on the first switch and
> restores them verbatim — subclasses that build their own frame (`SolutionExplorer`,
> `GitVersionControl`, `PropertiesExplorer`, `TODOSearch`) keep their spacing. Panels added to a side
> stack later inherit the stack's active style in `UtilityTabManager.add_panel`.

### 5.3 Theme token extraction

The QSS is parsed for the first `background-color` / `color` under `QMainWindow, QWidget` and under `UtilityTabBar::tab:selected`:

| Token | Source | Default |
|---|---|---|
| `_qss_bg` | `QMainWindow, QWidget { background-color }` | `#1E1E1E` |
| `_qss_fg` | `QMainWindow, QWidget { color }` | `#CCCCCC` |
| `_qss_sel` | `UtilityTabBar::tab:selected { background-color }` | — |
| `_qss_terminal_bg` | `QPlainTextEdit#terminalOutputText { background-color }` (falls back to `_qss_bg`) | `_qss_bg` |

If you add a new QSS theme, keep these selectors present, otherwise the terminal and selection colors will not follow the theme.

### 5.4 Editor palette schema (`editor/Ironica/themes/<name>.json`)

```json
{
  "theme": "dark",
  "name": "Dark",
  "palette": {
    "KEYWORD_COLOR": "#C586C0",
    "BUILTIN_COLOR": "#E06B96",
    "DEFINITION_COLOR": "#DCDCAA",
    "CLASS_COLOR": "#4EC9B0",
    "STRING_COLOR": "#CE9178",
    "NUMBER_COLOR": "#B5CEA8",
    "COMMENT_COLOR": "#898989",
    "DECORATOR_COLOR": "#D7BA7D",
    "ADDITIONAL_COLOR": "#569CD6",
    "OPERATOR_COLOR": "#D4D4D4",
    "BRACKET_COLOR": "#FFD700",
    "BRACKET2_COLOR": "#C678DD",
    "BRACKET3_COLOR": "#61AFEF",
    "EXCEPTION_COLOR": "#FF6B6B",
    "IMPORT_COLOR": "#82AAFF",
    "VARIABLE_COLOR": "#9CDCFE",
    "HEADER_COLOR": "#82AAFF",
    "PREPROC_COLOR": "#D7BA7D",
    "ERROR_COLOR": "#F14C4C",
    "WARNING_COLOR": "#FCC700",
    "CHECK_COLOR": "#C586C0",
    "TYPO_COLOR": "#3794FF",
    "INFO_COLOR": "#4EC9B0"
  }
}
```

All 23 keys are required — a missing key means the token falls back to a hard-coded default.

### 5.5 Runtime theming engine

`editor/Ironica/retheme.py`:

| Symbol | Purpose |
|---|---|
| `theme_palette(theme_name)` | Load and cache a theme JSON palette. |
| `RethemeEngine.current_theme(window)` | Resolve the active theme from the window. |
| `RethemeEngine.apply_current(window)` | Re-apply to every open editor. |
| `RethemeEngine._iter_editors(window)` | Walk the widget tree and find `CodeEditor` instances. |

---

## 6. How to Add UI Elements

### 6.1 A new toolbar button

1. Add an entry to `editor/base/json/optionbar.json` (or `leftbar.json` / `rightbar.json`).
2. Implement the method on the window (or in `EditorAPI` / `MenusAPI`), named exactly as the `callback` string.
3. Icons live under `assets/menus/` (chrome and menu items).

### 6.2 A new menu item

1. Add an entry to `editor/base/json/menus.json` under the right top-level key, using `"action": "set_<name>"`.
2. Implement `set_<name>` on the window (usually in `editor/api/menus_api.py`).
3. If it should be state-dependent, extend `_editor_action_flags()` in `editor/base/titleBar.py:248`.
4. To give it a key, add (or extend) an entry in `editor/base/json/shortcuts.json` and list the action in
   `menu_actions`; run `tests/shortcuts_test/` to prove the key does not overlap another binding.

### 6.3 A new side panel

1. Subclass `PanelShell` (`editor/utils/panel_shell.py`) and emit `close_requested` on close.
2. Instantiate it in `WorkspaceContainer._populate_panels()` (`workspace_container.py:296`).
3. Register it in the table at `workspace_container.py:81-148` with a unique `panel_id`.
4. Add a toggle method (`_toggle_<panel>`) on the window and wire it into a bar JSON.
5. Float/dock comes for free — `WorkspaceContainer` calls `set_registration_info(...)` right after `register_panel`, and `PanelShell` supplies the float button.

> Do **not** re-implement the float button in the subclass: `PanelShell._build_header_row` already creates `undock_btn` and wires it to `toggle_float`. Override `_header_right_widgets()` for extra header widgets instead.

### 6.4 A new bottom-dock tab

1. Create the widget.
2. Add it to `UtilsContainer._stack` (`editor/Ironica/ui_build.py:130-137`).
3. Update `EditorAPI._toggle_lower_panel` if it needs a dedicated switch.

### 6.5 A new theme

1. `editor/qss/<name>.qss` — copy `dark.qss` (the Darcula reference) and change only colour values, so the
   theme keeps the `@chrome-style: classic` marker and every classic selector (`StripeButton`,
   `ToolWindowStripe`, `QWidget#PanelHeader`, `QFrame#VerticalSidebar[side=…]`). **Keep the
   `QMainWindow, QWidget` and `UtilityTabBar::tab:selected` selectors.** All shipped themes share
   `dark.qss`'s structure exactly; only colours differ.
2. `editor/Ironica/themes/<name>.json` — copy an existing palette. Every token category must differ from the
   editor text colour and from the other categories (`tests/gui_qa_test/test_chrome_classic_style.py`).
3. Add `_set_theme_<name>()` to `EditorAPI`.
4. Add the theme to the View › Themes submenu in `editor/base/json/menus.json` and to `THEMES` in
   `editor/utils/tools/settings_dialog.py`.

An islands theme follows the same steps with `@chrome-style: islands`: its stylesheet is `dark.qss`
recoloured rule for rule (frame-coloured title bar, options bar, side stripes and status bar;
island-coloured panels and editor), followed by one trailing `Islands` block that styles
`WorkspaceContainer`, `QSplitter#WorkspaceSplitter` and `IslandCorner`
(`tests/gui_qa_test/test_islands_themes.py`).

---

## 7. QSS Conventions

- Style sheets are **global** (`QMainWindow.setStyleSheet`) and cascade to every child. Prefer setting a property on a specific widget class over a global `QPushButton` rule when you only want one widget affected.
- Widgets that need custom painting (title bar, tab bar, status bar, explorer tree) paint in `paintEvent` and read the theme colors from the palette, **not** from hard-coded hex values.
- Icons are resolved through `ResourceManager`, which also rewrites `url()` references for the frozen build (`sys._MEIPASS`).
- `editor/Ironica/inspector/binding.py` and other native-backed widgets need explicit background colors because QSS does not affect native child windows.
- The Properties **Project Metadata** grid (`SolutionPropertiesGrid._tree_style`) paints **no** separator line between its rows — the options read as one continuous list. The sibling **File Properties** grid (`FilePropertiesGrid._tree_style`) still draws a `border-bottom` per row.

---

## 8. Responsive Behaviour

All docked-area sizes derive from the screen the window is on (`editor/base/window_frame.py::layout_metrics_for`):

| Metric | Formula (logical px) | 1366x730 | 1920x1040 |
|---|---|---|---|
| Side panel default width | 20% of width, clamped 200-380 | 273 | 380 |
| Side panel minimum width | 12% of width, clamped 150-250 | 164 | 230 |
| Editor minimum width | 22% of width, clamped 240-300 | 300 | 300 |
| Bottom dock minimum height | 16% of height, clamped 110-180 | 117 | 166 |
| Editor row minimum height | 28% of height, clamped 150-320 | 204 | 291 |
| Dock opening share | 35% of the vertical splitter | | |

| Concern | Mechanism |
|---|---|
| Applying metrics | `WorkspaceContainer.apply_screen_metrics(available)`; called from `DreamStudio.adapt_to_screen()` at construction and on screen/available-geometry changes (`FramelessWindowController`). |
| Startup widths | `_apply_initial_layout` activates the default panels, then sets `[side, center, side]` from `_side_width_for(width, 2)`. |
| Window resize | Only the editor column stretches (stretch factors set after `addWidget`). |
| Panel minimums | Each panel's designed minimum (`_design_min_width`) is capped at the screen's default panel width. |
| Opening the dock | `hero_window.lower_dock_sizes()` (proportional, bounded by the minimums). |
| Window never exceeds the screen | `fit_minimum_to_screen`; the options and status bars use `Ignored` horizontal policy. |
| Splitter persistence | `_top_horizontal_splitter.splitterMoved` → `_on_splitter_moved` saves user widths; restored after minimize. |
| Editor zoom | `CodeEditor.set_font_size` / `DreamTabbedEditor.set_font_size` with `Ctrl+`/`Ctrl-`. |

## 9. Common UI Pitfalls

| Pitfall | Consequence | Prevention |
|---|---|---|
| Calling a widget method from a worker thread | Random crashes | Emit a signal; connect it on the GUI thread. |
| `setStyleSheet` on an individual widget after the global theme is applied | The global theme no longer cascades correctly | Route everything through `_apply_theme_content`. |
| Adding a QSS theme without the token selectors | Terminal and selection colors stay dark | Keep `QMainWindow, QWidget` + `UtilityTabBar::tab:selected`. |
| Adding a theme JSON with a missing palette key | Silent fallback to the default color | Copy an existing theme file wholesale. |
| Renaming a bar `callback` string | The button silently does nothing | The bar resolves the method by `getattr` — verify the name matches exactly. |
| Using `"callback"` in `menus.json` (instead of `"action"`) | The menu entry is ignored | Match the file's existing convention. |
| Reordering `UtilsContainer._stack` | The terminal/problems toggle breaks | Keep the terminal at index 0 and problems at index 1. |
| Forgetting to un-hide `_lower_widget` after a workspace change | The bottom dock stays collapsed | `_hide_show_terminal` manages the splitter sizes explicitly. |
