@echo off
rem Checks the bundled Python, creates a desktop shortcut and starts Skvoz.
rem All the logic is in start.ps1: cmd misreads batch files with non-ASCII text, so keep this file ASCII only.
rem Files from a downloaded ZIP carry the Zone.Identifier mark: RemoteSigned refuses unsigned .ps1 with it.
rem Unblock-File (a cmdlet, not a script) removes the mark from the program's own .ps1 files only.
set "SKVOZ_DIR=%~dp0"
powershell -NoProfile -Command "Get-ChildItem -LiteralPath $env:SKVOZ_DIR -Filter *.ps1 -Recurse | Unblock-File"
powershell -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0start.ps1" %*