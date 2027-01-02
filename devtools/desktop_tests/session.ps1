# Runs on the desktop of the signed-in user of the other PC, started by the scheduled task
# keyrein-desktop-tests. Writes output.log, what pytest or a failed uv sync printed, to the
# folder of the run, and result.txt last of all.
$root = $PSScriptRoot
$run = "$root\runs\$((Get-Content "$root\current.txt" -Raw).Trim())"
$env:UV_PYTHON_INSTALL_DIR = "$root\python"; $env:UV_CACHE_DIR = "$root\cache"; $env:UV_PROJECT_ENVIRONMENT = "$root\venv"
$env:PYTHONIOENCODING = 'utf-8'
$only = (Get-Content "$run\tests.txt" -Raw).Trim()
Set-Location "$root\src"
Add-Type -Namespace Win -Name Input -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool GetCursorPos(out long p);
[DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(System.IntPtr h);
'@
Add-Type -AssemblyName System.Windows.Forms
# Only that of this session: another user may be signed in too, and theirs cannot be stopped.
$session = (Get-Process -Id $PID).SessionId
function Get-Rdpclip { Get-Process rdpclip -ErrorAction SilentlyContinue | Where-Object SessionId -eq $session }
function Invoke-Uv([string]$arguments, [int]$minutes) {
    $uv = Start-Process cmd.exe -PassThru -WindowStyle Hidden -ArgumentList "/d /c `"`"$root\bin\uv.exe`" $arguments > `"$run\output.log`" 2>&1`""
    [void]$uv.Handle  # ExitCode stays empty without it
    $end = (Get-Date).AddMinutes($minutes)
    while (!$uv.WaitForExit(100) -and (Get-Date) -lt $end) { [Windows.Forms.Application]::DoEvents() }
    if ($uv.HasExited) { return $uv.ExitCode }
    taskkill.exe /pid $uv.Id /t /f | Out-Null
    throw "stopped after $minutes minutes: uv $arguments"
}
$behind = New-Object Windows.Forms.Form -Property @{ Text = 'keyrein desktop tests'; Width = 400; Height = 100 }
$clip = $false
try {
    # Here and not in remote.ps1: over SSH, Windows does not let a user without the rights of an
    # administrator through the junction that uv makes for its Python (error 448).
    if (Invoke-Uv 'sync --locked' 5) { throw 'uv sync failed' }
    Remove-Item "$run\output.log"
    # Refused while the session is locked or its Remote Desktop window is minimized. Without this
    # check about 25 tests fail, and one of them waits for more than 5 minutes.
    $point = 0L
    if (![Win.Input]::GetCursorPos([ref]$point)) { throw 'no input: the Remote Desktop window of this session is minimized or has to be shown anew, or the session is locked' }
    # While a window of an administrator's program is in front, Windows refuses to let the tests
    # move the pointer. When a test closes its window, the one behind it comes to the front, so a
    # window of our own stays there until the end.
    $behind.Show()
    [void][Win.Input]::SetForegroundWindow($behind.Handle)
    [Windows.Forms.Application]::DoEvents()
    if (![Win.Input]::SetCursorPos($point -band 0xffffffffL, $point -shr 32)) { throw 'the pointer cannot be moved: a window of an administrator is in front' }
    # rdpclip shares the clipboard with the PC at the other end of Remote Desktop; the tests replace it.
    $running = Get-Rdpclip
    if ($running) {
        $clip = $true
        $running | Stop-Process -Force -ErrorAction Stop
        $running | Wait-Process -Timeout 10 -ErrorAction SilentlyContinue
        if (Get-Rdpclip) { throw 'rdpclip does not stop' }
    }
    $code = Invoke-Uv "run --locked --no-sync -m pytest $only --desktop -m desktop --tb=short -q -rfEs --durations=5" 6
    $result = "exit=$code"
} catch {
    $result = "$_"
} finally {
    $behind.Close()
    if ($clip) { Start-Process "$env:SystemRoot\System32\rdpclip.exe" -WorkingDirectory $env:SystemRoot }
    # Renamed when complete: remote.ps1 reads it as soon as it is there.
    Set-Content "$run\result.tmp" $result
    Move-Item "$run\result.tmp" "$run\result.txt"
}
