# ClutterAI v1.0 Release Checklist

Use this checklist before sharing an installer build publicly.

## 1. Automated build checks (developer machine)

- [ ] `app/__init__.py` has the target release `__version__` (currently `1.0.0`).
- [ ] `tools/build_windows.ps1` completed with exit code 0.
- [ ] `pytest` passed with 0 failures.
- [ ] `dist\ClutterAI\ClutterAI.exe --selftest --selftest-out dist\selftest.json` exited `0` with `overall_passed: true`.
- [ ] PDFium DLL is present inside `dist\ClutterAI\`.
- [ ] No `.env`, API keys, or local `.db` files exist inside `dist\ClutterAI\`.
- [ ] `installer\Output\ClutterAI-Setup-1.0.0.exe` exists and size is recorded.

## 2. Verify installer SHA-256 hash

Generate the checksum with PowerShell and publish it alongside the installer:

```powershell
Get-FileHash .\installer\Output\ClutterAI-Setup-1.0.0.exe -Algorithm SHA256
```

Users can verify their downloaded file matches the published hash using the same command.

## 3. Clean Windows machine test (no Python installed)

Test on a clean Windows 10 or Windows 11 VM/PC without Python or Tesseract installed:

- [ ] **SmartScreen warning (unsigned exe):** Because v1.0 is not code-signed, Windows SmartScreen will display *"Windows protected your PC"*. Click **More info** → **Run anyway**.
- [ ] Installer completes per-user install into `%LOCALAPPDATA%\Programs\ClutterAI` without asking for administrator rights.
- [ ] Start menu shortcut (and optional desktop shortcut) show the ClutterAI icon clearly and launch the app.
- [ ] App opens cleanly with no console window and loads `Bricolage Grotesque`, `Hanken Grotesk`, and `JetBrains Mono`.
- [ ] Both `Daylight` and `Night desk` themes look clean at 100%, 125%, and 150% DPI scaling.
- [ ] Scan → Analyze → Review → Plan → Hold Seal → Apply on a sample folder of real documents works without errors.
- [ ] `Needs Review` items remain in their original location and are counted as **Left for review**.
- [ ] Clicking **Undo all** restores every moved file to its original path and removes empty `ClutterAI_Organized` folders.
- [ ] **History** opens immediately without hanging and shows the run and undo status.
- [ ] **Settings → Advanced → How to install** opens the UB Mannheim Tesseract page in the default browser.
- [ ] **Settings → About** displays `v1.0.0` and the open-source licenses list.
- [ ] Uninstall with *"Also remove history and settings?"* = **No**: verify `%LOCALAPPDATA%\ClutterAI` still exists.
- [ ] Reinstall and uninstall with **Yes**: verify `%LOCALAPPDATA%\ClutterAI` is removed.
