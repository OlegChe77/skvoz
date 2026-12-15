' Silent launcher for the desktop shortcut. Keep this file ASCII only.
' python\ is bundled -> start launcher.py without a console window (it asks for admin rights and opens the window).
' python\ broken or missing -> run Skvoz.bat in a minimized window: it restores Python and starts the program.
Option Explicit
Dim fso, sh, dir, py
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
py = dir & "\python\pythonw.exe"
sh.CurrentDirectory = dir
If fso.FileExists(py) And fso.FileExists(dir & "\python\python311.dll") And fso.FileExists(dir & "\python\python311._pth") Then
    sh.Run """" & py & """ launcher.py", 0, False
Else
    sh.Run "cmd.exe /c """"" & dir & "\Skvoz.bat"" --hidden""", 7, False
End If