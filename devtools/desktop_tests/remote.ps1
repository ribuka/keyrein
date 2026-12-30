param([Parameter(Mandatory)][ValidateSet('Prepare', 'Run')][string]$Step)
# Runs on the other PC over SSH, started by ssh.py. SSH has no desktop, so the tests
# themselves run in session.ps1, which a scheduled task starts in the signed-in session.
# Exit code of Run: that of pytest, 10 when the session takes no input, or 2 when the tests
# did not run for another reason.
trap { "$_"; exit 2 }  # Without it, an error ends in 1, as a failed test does.
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ProgressPreference = 'SilentlyContinue'
$root = $PSScriptRoot
$task = 'keyrein-desktop-tests'
$out = "$root\out"

if ($Step -eq 'Prepare') {
    $env:UV_PYTHON_INSTALL_DIR = "$root\python"; $env:UV_CACHE_DIR = "$root\cache"; $env:UV_PROJECT_ENVIRONMENT = "$root\venv"
    New-Item -ItemType Directory -Force "$root\src", $out | Out-Null
    Get-ChildItem "$root\src" -Force | Remove-Item -Recurse -Force -ErrorAction Stop
    tar.exe -xf "$root\src.tar" -C "$root\src"
    if ($LASTEXITCODE) { 'tar failed'; exit 2 }
    Remove-Item "$root\src.tar"
    Set-Location "$root\src"
    $log = cmd /d /c "`"$root\bin\uv.exe`" sync --locked 2>&1"
    if ($LASTEXITCODE) { $log; exit 2 }
    if (!(Get-ScheduledTask $task -ErrorAction SilentlyContinue)) {
        $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File $root\session.ps1"
        $principal = New-ScheduledTaskPrincipal -UserId "$env:COMPUTERNAME\$env:USERNAME" -LogonType Interactive -RunLevel Limited
        $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 20) -MultipleInstances IgnoreNew
        Register-ScheduledTask $task -Action $action -Principal $principal -Settings $settings -ErrorAction Stop `
            -Description 'Desktop tests of keyrein. No trigger: started over SSH by devtools/desktop_tests.' | Out-Null
        "registered the task $task"
    }
    exit 0
}

$session = (qwinsta $env:USERNAME) -match '\sActive\s'
if (!$session) { "the session of $env:USERNAME is not connected"; exit 2 }
Remove-Item "$out\*" -Force -ErrorAction SilentlyContinue
Start-ScheduledTask $task -ErrorAction Stop
$end = (Get-Date).AddMinutes(8)
while (!(Test-Path "$out\result.txt") -and (Get-Date) -lt $end) { Start-Sleep 1 }
if (!(Test-Path "$out\result.txt")) { 'no result after 8 minutes'; exit 2 }
$result = (Get-Content "$out\result.txt" -Raw).Trim()
if (Test-Path "$out\pytest.log") { Get-Content "$out\pytest.log" -Encoding UTF8 }
"result: $result"
if ($result -match '^exit=(\d+)$') { exit [int]$Matches[1] }
if ($result -like 'no input:*') { exit 10 }
exit 2
