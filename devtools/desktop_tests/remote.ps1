param([switch]$Remove)
# Runs on the other PC over SSH, started by ssh.py, from the folder that holds the files of
# this run. SSH has no desktop, so the tests themselves run in session.ps1, which a scheduled
# task starts in the signed-in session.
# Exit code: that of pytest, 10 when the session takes no input, or 2 when the tests did not
# run for another reason.
# -Remove deletes the folder instead, unless a run is still in progress.
trap { "$_"; exit 2 }  # Without it, an error ends in 1, as a failed test does.
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ProgressPreference = 'SilentlyContinue'
$run = $PSScriptRoot
$root = Split-Path (Split-Path $run)
$task = 'keyrein-desktop-tests'

# The cmdlets for scheduled tasks refuse a user without the rights of an administrator over SSH,
# and Get-ScheduledTask hides the task of another user. This interface does neither.
$service = New-Object -ComObject Schedule.Service
$service.Connect()
$tasks = $service.GetFolder('\')

function Test-TaskBusy {
    try { $state = $tasks.GetTask($task).State }
    catch [IO.FileNotFoundException] { return $false }  # There is no such task.
    catch { throw "cannot read the scheduled task $task, which another user may have made: $_" }
    $state -in 2, 4  # queued, running
}

# One run at a time, from whichever PC and as whichever user. Windows drops the mutex however this
# process ends. The task goes on when the connection breaks, so it is checked as well.
$first = $false
try { $lock = [Threading.Mutex]::new($false, "Global\$task", [ref]$first) }
catch [UnauthorizedAccessException] { }  # It is there, and belongs to another user.
if (!$first -or (Test-TaskBusy)) { "another run is in progress on $env:COMPUTERNAME"; exit 2 }
if ($Remove) { Remove-Item $run -Recurse -Force; exit 0 }

# Left behind by runs whose connection broke.
Get-ChildItem "$root\runs" -Directory | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-1) } |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

$env:UV_PYTHON_INSTALL_DIR = "$root\python"; $env:UV_CACHE_DIR = "$root\cache"; $env:UV_PROJECT_ENVIRONMENT = "$root\venv"
New-Item -ItemType Directory -Force "$root\src", "$root\bin" | Out-Null
if (Test-Path "$run\uv.exe") { Move-Item "$run\uv.exe" "$root\bin\uv.exe" -Force -ErrorAction Stop }
Get-ChildItem "$root\src" -Force | Remove-Item -Recurse -Force -ErrorAction Stop
tar.exe -xf "$run\src.tar" -C "$root\src"
if ($LASTEXITCODE) { 'tar failed'; exit 2 }
Set-Location "$root\src"
$log = cmd /d /c "`"$root\bin\uv.exe`" sync --locked 2>&1"
if ($LASTEXITCODE) { $log; exit 2 }

$session = (qwinsta $env:USERNAME) -match '\sActive\s'
if (!$session) { "the session of $env:USERNAME is not connected"; exit 2 }
Copy-Item "$run\session.ps1" "$root\session.ps1" -ErrorAction Stop
Set-Content "$root\current.txt" (Split-Path $run -Leaf) -ErrorAction Stop
Remove-Item "$run\result.txt", "$run\pytest.log" -ErrorAction SilentlyContinue
$definition = $service.NewTask(0)
$definition.RegistrationInfo.Description = 'Desktop tests of keyrein. No trigger: started over SSH by devtools/desktop_tests.'
$interactive = 3  # in the signed-in session of the user
$definition.Principal.LogonType = $interactive
$definition.Principal.RunLevel = 0  # without the rights of an administrator
$definition.Settings.ExecutionTimeLimit = 'PT20M'
$definition.Settings.MultipleInstances = 2  # ignore a new one
$action = $definition.Actions.Create(0)  # start a program
$action.Path = 'powershell.exe'
$action.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$root\session.ps1`""
$createOrUpdate = 6
[void]$tasks.RegisterTaskDefinition($task, $definition, $createOrUpdate, $null, $null, $interactive)
[void]$tasks.GetTask($task).Run($null)

$end = (Get-Date).AddMinutes(8)
while (!(Test-Path "$run\result.txt") -and (Get-Date) -lt $end) { Start-Sleep 1 }
if (!(Test-Path "$run\result.txt")) { 'no result after 8 minutes'; exit 2 }
# The task ends a moment after it wrote the result. The next run has to find it ended.
$end = (Get-Date).AddSeconds(30)
while ((Test-TaskBusy) -and (Get-Date) -lt $end) { Start-Sleep -Milliseconds 200 }
$result = (Get-Content "$run\result.txt" -Raw).Trim()
if (Test-Path "$run\pytest.log") { Get-Content "$run\pytest.log" -Encoding UTF8 }
# test_win_start_menu.py sometimes cannot delete its own shortcut, which can hide the one of the
# next run from the Start menu. Only a person can tell whose it is, so nothing here deletes it.
Get-ChildItem "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Keyhac test *.lnk" |
    ForEach-Object { "left in the Start menu: $($_.FullName) (delete it if a test made it)" }
"result: $result"
if ($result -match '^exit=(\d+)$') { exit [int]$Matches[1] }
if ($result -like 'no input:*') { exit 10 }
exit 2
