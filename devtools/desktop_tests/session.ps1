# Runs on the desktop of the signed-in user of the other PC, started by the scheduled task
# keyrein-desktop-tests. Writes pytest.log to the folder of the run, and
# result.txt last of all.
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
$behind = New-Object Windows.Forms.Form -Property @{ Text = 'keyrein desktop tests'; Width = 400; Height = 100 }
$clip = $false
# The shortcuts that tests made and did not delete. Only these are deleted, never one that looks alike.
$leftBehind = "$root\shortcuts.txt"
function Get-Shortcuts { (Get-ChildItem "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Keyhac test *.lnk").FullName }
$before = $null
try {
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
    if (Get-Process rdpclip -ErrorAction SilentlyContinue) {
        $clip = $true
        Stop-Process -Name rdpclip -Force -ErrorAction Stop
        Wait-Process -Name rdpclip -Timeout 10 -ErrorAction SilentlyContinue
        if (Get-Process rdpclip -ErrorAction SilentlyContinue) { throw 'rdpclip does not stop' }
    }
    # test_win_start_menu.py sometimes cannot delete its own shortcut. One left behind has the same
    # target as the next one, and hides it from the Start menu.
    $old = @(Get-Content $leftBehind -Encoding UTF8 -ErrorAction SilentlyContinue)
    $old | Remove-Item -ErrorAction SilentlyContinue
    $before = @(Get-Shortcuts | Where-Object { $_ -notin $old })
    $tests = Start-Process cmd.exe -PassThru -WindowStyle Hidden -ArgumentList "/d /c `"`"$root\bin\uv.exe`" run --locked --no-sync -m pytest $only --desktop -m desktop --tb=short -q -rfEs --durations=5 > `"$run\pytest.log`" 2>&1`""
    [void]$tests.Handle  # ExitCode stays empty without it
    $end = (Get-Date).AddMinutes(6)
    while (!$tests.WaitForExit(100) -and (Get-Date) -lt $end) { [Windows.Forms.Application]::DoEvents() }
    if ($tests.HasExited) { $result = "exit=$($tests.ExitCode)" }
    else { taskkill.exe /pid $tests.Id /t /f | Out-Null; $result = 'stopped after 6 minutes' }
} catch {
    $result = "$_"
} finally {
    $behind.Close()
    if ($null -ne $before) { Set-Content $leftBehind @(Get-Shortcuts | Where-Object { $_ -notin $before }) -Encoding UTF8 }
    if ($clip) { Start-Process "$env:SystemRoot\System32\rdpclip.exe" -WorkingDirectory $env:SystemRoot }
    # Renamed when complete: remote.ps1 reads it as soon as it is there.
    Set-Content "$run\result.tmp" $result
    Move-Item "$run\result.tmp" "$run\result.txt"
}
