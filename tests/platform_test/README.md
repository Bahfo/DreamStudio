# Platform Test Suite

Cross-platform compatibility tests: DreamStudio must run unchanged on Linux (X11 and Wayland, any
desktop) and on Windows 10/11.

## Scope
Windows is simulated on the Linux test host: a Python process without `signal.SIGKILL` imports the
whole startup chain, Windows path semantics come from `ntpath`, pywinpty is replaced by a fake module,
and Windows file locks are simulated with `PermissionError`. Static guards scan the source tree so
locale-dependent text I/O and console-flashing subprocesses cannot be reintroduced.

Covered: `editor/utils/platform_support.py`, terminal shell/ConPTY integration, Run command-line
quoting, QSS path handling, native library naming, diagnostics and VCS path keys, atomic saves under
file locks, window-manager drags, the Windows launcher and the Windows-only requirement.

## Known limitations
These tests do not execute on a real Windows machine; behaviour that depends on the Windows desktop
itself (ConPTY rendering, Aero Snap, taskbar grouping) still needs a manual check on Windows 10/11.

## Run
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m pytest tests/platform_test/ -p no:cacheprovider -q
