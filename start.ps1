# Skvoz launcher: checks the bundled Python, puts a shortcut on the desktop and starts the program.
# Called from Skvoz.bat (with a window) and from launch.vbs with --hidden (if python\ is broken).
# Keep this file ASCII only: Windows PowerShell 5.1 misreads UTF-8 without BOM.

$AppName = 'Skvoz'
$Host.UI.RawUI.WindowTitle = $AppName
Set-Location $PSScriptRoot
$Hidden = $args -contains '--hidden'

# The program's own Python (embedded 3.11, standard library only) lives in python\.
# Downloading from python.org (tools\get_python.ps1) is only a fallback if the folder is broken or empty.
. (Join-Path $PSScriptRoot 'tools\get_python.ps1')
$PyDir = Join-Path $PSScriptRoot 'python'
$Python = Join-Path $PyDir 'python.exe'

function Fail($message) {
    if ($Hidden) {
        Add-Type -AssemblyName System.Windows.Forms
        [System.Windows.Forms.MessageBox]::Show($message, $AppName, 'OK', 'Error') | Out-Null
        exit 1
    }
    Write-Host $message -ForegroundColor Red
    Read-Host 'Press Enter to close this window'
    exit 1
}

function Test-Python {
    if (-not (Test-Path $Python)) { return $false }
    try {
        & $Python -c 'import sys, ctypes, ssl; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>$null | Out-Null
        return $LASTEXITCODE -eq 0
    } catch { return $false }
}

if (-not (Test-Python)) {
    Write-Host 'The bundled Python is broken or missing, downloading it (internet needed)...'
    if (-not (Install-EmbeddedPython $PyDir) -or -not (Test-Python)) {
        Fail 'Could not install Python. Check your internet connection and start again.'
    }
}

$link = Join-Path ([Environment]::GetFolderPath('Desktop')) "$AppName.lnk"
# A shortcut that leads to a folder that is gone (the program was moved or unpacked anew) is re-made for this copy.
# A shortcut to another copy that still exists is left alone.
$broken = $false
if (Test-Path $link) {
    try {
        $old = (New-Object -ComObject WScript.Shell).CreateShortcut($link).Arguments.Trim('"', ' ')
        $broken = -not $old -or -not (Test-Path -LiteralPath $old)
    } catch { $broken = $false }
}
if ($broken -or -not (Test-Path $link)) {
    try {
        $s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
        $s.TargetPath = Join-Path $env:WINDIR 'System32\wscript.exe'
        $s.Arguments = '"' + (Join-Path $PSScriptRoot 'launch.vbs') + '"'
        $s.WorkingDirectory = $PSScriptRoot
        $s.IconLocation = (Join-Path $PSScriptRoot 'web\icon.ico') + ',0'
        $s.Description = 'Skvoz: bypass of site blocking (zapret, no VPN)'
        $s.Save()
        Write-Host "A shortcut `"$AppName`" appeared on the desktop."
    } catch { Write-Host ('Could not create the shortcut: ' + $_.Exception.Message) }
}

Start-Process -FilePath (Join-Path $PyDir 'pythonw.exe') -ArgumentList 'launcher.py' -WorkingDirectory $PSScriptRoot
if (-not $Hidden) { Write-Host 'Done. Windows will ask for administrator rights - answer Yes.' -ForegroundColor Green; Start-Sleep -Seconds 3 }