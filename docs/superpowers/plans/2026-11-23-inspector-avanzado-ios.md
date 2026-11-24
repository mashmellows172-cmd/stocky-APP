# Stocky Advanced iOS Inspector Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace Stocky's single scrolling settings column with the approved three-destination navigation rail, collapsible contextual inspector, and synchronized quick-settings bar.

**Architecture:** Keep all product state and document-generation behavior in the existing `App` class. Reshape only the Tkinter composition: a fixed rail selects one contextual inspector, a strict accordion owns formatting controls, and a quick bar binds to the same Tk variables so it never becomes a second source of truth.

**Tech Stack:** Python 3.12+, Tkinter/ttk, existing Stocky theme and configuration APIs; no new dependencies.

**Spec:** `docs/superpowers/specs/2026-11-23-panel-ajustes-ios-design.md`

## Global Constraints

- Preserve the existing local modifications in `stocky/ui.py` and `stocky/theme.py`; edit the current files incrementally.
- Preserve report parsing, preview generation, printing, batch printing, PDF/Excel output, barcode behavior, user data and existing preset/config compatibility.
- Use `Segoe UI Variable`/`Segoe UI`; do not require SF Pro or any new font/dependency.
- Keep Spanish UI copy and the normal Windows title bar.
- Do not add or run automated test suites without a new explicit user request.
- Verification is limited to module compilation/import, lint on touched files, source review, and manual visual/interaction checks.
- The UI must remain usable from the keyboard with visible focus and must not communicate selection through color alone.
- The delivered Windows application must run on the destination PC without Python, pip, administrator permissions or installing runtime packages.

## Review Focus

- Collapsed inspector: every rail destination must reopen the panel and activate the requested destination in one action.
- Shared variables: quick-bar density/orientation controls and inspector controls must remain synchronized without duplicate traces or refresh storms.
- Hidden area rows: filtering must never uncheck areas or change their original order; disabled/busy state must still reach every area checkbutton.
- Preset changes: saving or applying a preset must refresh the visible preset list and all bound formatting controls without changing selected areas.
- Small window/DPI: rail labels, inspector controls, quick bar and bottom actions must remain readable at the existing 940×600 minimum.

---

### Task 1: Extend the iOS-inspired ttk design system

**Files:**
- Modify: `stocky/theme.py`

**Interfaces:**
- Consumes: existing `COLORS` and `apply(root)`.
- Produces: named styles used by later tasks: `Rail.TFrame`, `Rail.TButton`, `RailActive.TButton`, `Inspector.TFrame`, `InspectorTitle.TLabel`, `InspectorMeta.TLabel`, `Group.TFrame`, `GroupHeader.TButton`, `Quickbar.TFrame`, `Quick.TButton`, `Quick.TCombobox`, `Search.TEntry`, `Count.TLabel`, `Row.TCheckbutton`, and `DangerGhost.TButton`.

- [ ] **Step 1: Add semantic palette tokens**

  Extend `COLORS` with grouped background, selected blue wash, secondary surface, hover surface, focus border and subdued text tokens. Preserve all existing keys so the preview and current controls remain valid.

- [ ] **Step 2: Add rail and inspector styles**

  Configure fixed-surface frames, text/icon button states, active destination treatment, inspector title/meta labels and visible focus/disabled mappings. Use padding and 1 px borders available through `ttk`; do not introduce Canvas-rendered decoration.

- [ ] **Step 3: Add group, quick-bar and row styles**

  Define compact grouped rows, accordion headers, quick controls, search, counters and right-aligned checkbutton treatment. Keep `Accent.TButton`, `Ghost.TButton`, notebook and existing input styles compatible.

- [ ] **Step 4: Verify the theme module**

  Run: `python -m py_compile stocky/theme.py`
  Expected: exit code 0 and no output.

  Run: `python -m ruff check stocky/theme.py`
  Expected: exit code 0 and no diagnostics.

---

### Task 2: Build the navigation rail, collapsible shell and quick bar

**Files:**
- Modify: `stocky/ui.py`

**Interfaces:**
- Consumes: Task 1 style names; existing format variables and `_schedule()`.
- Produces: `_show_inspector(destination: str) -> None`, `_set_inspector_collapsed(collapsed: bool) -> None`, `_build_quickbar(parent: ttk.Frame) -> None`, `_update_ui_summary() -> None`; instance state `_inspector_destination`, `_inspector_collapsed`, `_inspector_frame`, `_inspector_content`, `_rail_buttons`, and `quick_areas_button`.

- [ ] **Step 1: Reshape the main workspace grid**

  Keep the top and bottom bars intact. In the body, place the left shell in column 0 and a right workspace frame in column 1. The right workspace owns a quick bar in row 0 and the existing notebook in row 1 with weight 1.

- [ ] **Step 2: Build the permanent navigation rail**

  Add visible icon-and-text destinations `Formato`, `Áreas`, and `Presets`. Initialize `Formato` as active. `_show_inspector(destination)` validates the destination, updates all rail button styles, rebuilds/shows the matching content, and reopens the inspector when it was collapsed.

- [ ] **Step 3: Add explicit collapse behavior**

  The inspector header contains a collapse button. `_set_inspector_collapsed(True)` hides only the inspector column and shrinks the shell to the rail; `False` restores the previous destination. Clicking any rail destination while collapsed reopens directly to that destination, including the already-selected one.

- [ ] **Step 4: Build the synchronized quick bar**

  Bind read-only density and orientation comboboxes to `self.v_density` and `self.v_orientation`; do not create mirror variables or extra traces. Add a `N áreas` button that calls `_show_inspector("areas")`. `_update_ui_summary()` updates this count and the inspector meta text after selection, format load, reset and preset application.

- [ ] **Step 5: Verify shell source and imports**

  Run: `python -m py_compile stocky/ui.py stocky/theme.py`
  Expected: exit code 0 and no output.

  Run: `python -m ruff check stocky/ui.py stocky/theme.py`
  Expected: exit code 0 and no diagnostics.

---

### Task 3: Implement the three contextual inspectors

**Files:**
- Modify: `stocky/ui.py`

**Interfaces:**
- Consumes: Task 2 shell and state; existing `_sync_format`, `_load_vars_from_format`, `_on_area_toggle`, `_select_all`, `_select_default`, `_save_preset`, `_apply_preset`, `_reset_format`.
- Produces: `_build_format_inspector(parent)`, `_show_format_group(group: str)`, `_build_areas_inspector(parent)`, `_filter_area_rows(*_)`, `_build_presets_inspector(parent)`, and `_refresh_presets_inspector()`; state `_format_group`, `v_area_filter`, `_area_rows`, and `_preset_list_host`.

- [ ] **Step 1: Build the strict Formato accordion**

  Add `Tipografía`, `Tabla`, and `Página` group headers. Exactly one group stays open; initialize `Tabla`. Reuse every existing format Tk variable and trace. Move fields into the groups specified by the design without altering ranges, mappings or `_sync_format()`.

- [ ] **Step 2: Build searchable area rows**

  Create one persistent row per report area and keep its existing `BooleanVar`. Search matches the zero-padded number or case-insensitive area name. Filtering uses grid show/hide only, retains report order and never writes selection. Keep every checkbutton in `_area_widgets` so busy-state disabling still works.

- [ ] **Step 3: Add area count and fast actions**

  Show `N de M seleccionadas`, `Todas`, and `Las de siempre` above the scrollable list. Update the count, top summary and quick-bar label after every selection path, including preset application and format reset where applicable.

- [ ] **Step 4: Replace the popup-only preset UI with an inspector**

  List saved preset names with an explicit `Aplicar` action, add `Guardar configuración actual`, and add a visually separated `Restablecer formato`. Empty state copy must be `Sin presets guardados`. Reuse the existing persistence methods and refresh the list after saving.

- [ ] **Step 5: Preserve state transitions**

  Applying/resetting format reloads bound variables, refreshes summary/meta content once and schedules one preview update through the existing debounce. Switching inspector destinations, filtering or collapsing does not schedule preview work.

- [ ] **Step 6: Verify inspector source**

  Run: `python -m py_compile stocky/ui.py stocky/theme.py`
  Expected: exit code 0 and no output.

  Run: `python -m ruff check stocky/ui.py stocky/theme.py`
  Expected: exit code 0 and no diagnostics.

---

### Task 4: Visual integration, manual interaction validation and documentation state

**Files:**
- Modify: `stocky/ui.py`
- Modify: `stocky/theme.py`
- Modify: `docs/superpowers/specs/2026-11-23-panel-ajustes-ios-design.md`

**Interfaces:**
- Consumes: complete UI from Tasks 1–3.
- Produces: visually balanced minimum-size and wide layouts; spec status/evidence reflecting only checks actually performed.

- [ ] **Step 1: Run the application with a real local report**

  Launch with `C:\Users\victus\Downloads\stock 24-10.xlsx`. Inspect the initial 1180×760 window and resize to the existing 940×600 minimum. Do not print, export, change system settings or modify report data.

- [ ] **Step 2: Check navigation and panel geometry manually**

  Verify all rail destinations, strict accordion behavior, inspector collapse/reopen from each destination, scrolling and visible focus. Fix clipping, weak hierarchy, inconsistent spacing or preview starvation found by the visual pass.

- [ ] **Step 3: Check shared state manually**

  Change density and orientation from both quick bar and inspector; search by area number and name; select/unselect visible areas; clear search; apply/save/reset a disposable preset only if it can be removed without harming user data. Do not fabricate validation for any step not safely exercised.

- [ ] **Step 4: Run allowed static verification**

  Run: `python -m py_compile stocky/ui.py stocky/theme.py`
  Expected: exit code 0 and no output.

  Run: `python -m ruff check stocky/ui.py stocky/theme.py`
  Expected: exit code 0 and no diagnostics.

- [ ] **Step 5: Run the Impeccable detector once**

  Run: `C:\Users\victus\.codex\skills\impeccable\scripts\impeccable.cmd detect --json stocky/ui.py stocky/theme.py`
  Expected: review every reported finding; fix applicable UI-quality issues or document why a finding does not apply to Tkinter.

- [ ] **Step 6: Record honest design status**

  Update the design document from `propuesto` to the actual implementation status and append only the manual/static validation that was performed, including remaining limits. Do not claim automated-suite coverage.

---

### Task 5: Produce and verify the no-install portable executable

**Files:**
- Modify: `herramientas/construir_exe.py`
- Modify: `README.md`
- Modify: `docs/superpowers/specs/2026-11-23-panel-ajustes-ios-design.md`
- Generate: `dist/Stocky.exe`
- Generate: `dist/LEEME Stocky.txt`

**Interfaces:**
- Consumes: approved UI at the final reviewed commit and runtime dependencies from `requirements.txt`.
- Produces: a single-file 64-bit Windows executable that contains Python and all application libraries and writes user configuration only under `%APPDATA%\Stocky`.

- [ ] **Step 1: Audit the existing PyInstaller recipe**

  Confirm the entry point, icon, one-file/windowed flags, PDFium collection and pywin32 hidden imports. Add only collection/hidden-import directives required by actual runtime imports; do not add an installer, elevation manifest or machine-wide write location.

- [ ] **Step 2: Make build prerequisites fail clearly**

  Before invoking PyInstaller, detect missing build-only modules and raise a concise message that distinguishes the build machine from the destination machine. The destination instructions must state that Python, pip and administrator rights are not required.

- [ ] **Step 3: Build in an isolated local environment**

  Use a project-local or temporary virtual environment to install `requirements.txt` and the pinned PyInstaller from `requirements-dev.txt`, then run `python herramientas/construir_exe.py`. This setup is build-machine-only and must not be copied to the destination PC.

- [ ] **Step 4: Verify the built artifact without installing anything**

  Launch the freshly built `dist/Stocky.exe` with `C:\Users\victus\Downloads\stock 24-10.xlsx` and isolated `APPDATA`. Verify the window opens, the new inspector is present, the preview renders, and closing succeeds. Do not print or export.

- [ ] **Step 5: Record artifact evidence**

  Record the real file size, SHA-256 and build date only after the fresh executable was built and launched. Update README/spec/LEEME with the verified portable behavior and remaining limits; do not claim testing on a second physical PC unless it happened.

