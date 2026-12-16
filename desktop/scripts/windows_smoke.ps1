# Installs the Windows build on a clean Windows machine and checks that it works, the way a user would meet it:
#   1. the NSIS installer installs silently for the current user;
#   2. the app starts, makes its Python environment on first run, and starts its backend;
#   3. the backend answers (/healthz, /api/auth/config) and serves the Studio;
#   4. a screenshot of the app window is saved;
#   5. the CPU engine trains, predicts and evaluates a small table with the installed Python (the CLI);
#   6. closing the app stops the backend (background mode off; it is on by default and keeps the tray and backend);
#   7. the uninstaller removes the program and keeps the user's data;
#   8. the MSI installs and uninstalls silently.
# Writes smoke/report.md, smoke/app.png and copies of the logs. Used by the desktop workflow (smoke-windows job).
#   powershell -File desktop/scripts/windows_smoke.ps1 -Bundle <folder with the installers>

param([Parameter(Mandatory = $true)][string]$Bundle, [string]$Out = "smoke")

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $Out | Out-Null
$Out = (Resolve-Path $Out).Path
$report = [System.Collections.Generic.List[string]]::new()
$failed = $false

function Note([string]$line) { Write-Host $line; $report.Add($line) }
function Step([string]$name, [scriptblock]$body) {
    $t = [Diagnostics.Stopwatch]::StartNew()
    try {
        $detail = & $body
        Note ("- PASS  {0} ({1:n0} s){2}" -f $name, $t.Elapsed.TotalSeconds, $(if ($detail) { ": $detail" } else { "" }))
        return $true
    } catch {
        Note ("- FAIL  {0} ({1:n0} s): {2}" -f $name, $t.Elapsed.TotalSeconds, $_.Exception.Message)
        $script:failed = $true
        return $false
    }
}
function Save-Report {
    $report.Insert(0, "# Windows installer check`n`n$(Get-Date -Format u), $([Environment]::OSVersion.VersionString)`n")
    $report | Set-Content -Encoding utf8 (Join-Path $Out "report.md")
}

$nsis = Get-ChildItem $Bundle -Recurse -Filter "*-setup.exe" | Select-Object -First 1
$msi = Get-ChildItem $Bundle -Recurse -Filter "*.msi" | Select-Object -First 1
$inst = Join-Path $env:LOCALAPPDATA "Vixana"           # NSIS currentUser install folder
$home_ = $inst                                          # the app's data folder (VIXANA_HOME) is the same folder
$log = Join-Path $home_ "logs\desktop-backend.log"
$script:exe = $null; $script:proc = $null; $script:port = $null; $script:appRoot = $null

Step "NSIS installer, silent, current user" {
    if (-not $nsis) { throw "no *-setup.exe in $Bundle" }
    $p = Start-Process $nsis.FullName -ArgumentList "/S" -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "exit code $($p.ExitCode)" }
    $script:exe = Get-ChildItem $inst -Filter "*.exe" | Where-Object { $_.Name -notlike "uninstall*" } | Select-Object -First 1
    if (-not $script:exe) { throw "no program in $inst" }
    $script:appRoot = (Get-ChildItem $inst -Recurse -Filter "serve.py" | Where-Object { $_.Directory.Name -eq "backend" } |
        Select-Object -First 1).Directory.Parent.FullName
    "$($nsis.Name) ($([math]::Round($nsis.Length / 1MB)) MB) -> $($script:exe.FullName); app files $($script:appRoot)"
} | Out-Null

$started = Step "first start: Python environment, engine install, backend ready" {
    $script:proc = Start-Process $script:exe.FullName -PassThru
    $deadline = (Get-Date).AddMinutes(25)
    while ((Get-Date) -lt $deadline) {
        if ($script:proc.HasExited) { throw "the app exited with code $($script:proc.ExitCode)" }
        if (Test-Path $log) {
            $crash = Select-String -Path $log -Pattern "Traceback \(most recent call last\)" | Select-Object -First 1
            if ($crash) {
                $tail = (Get-Content $log -Tail 3) -join " | "
                throw "the backend crashed on start: $tail"
            }
            $m = Select-String -Path $log -Pattern "Uvicorn running on http://127\.0\.0\.1:(\d+)" | Select-Object -Last 1
            if ($m) {
                $script:port = $m.Matches[0].Groups[1].Value
                try { Invoke-WebRequest "http://127.0.0.1:$($script:port)/healthz" -UseBasicParsing -TimeoutSec 3 | Out-Null; return "port $($script:port)" } catch {}
            }
        }
        Start-Sleep -Seconds 5
    }
    throw "backend not ready after 25 minutes"
}

if ($started) {
    Step "backend answers and serves the Studio" {
        $base = "http://127.0.0.1:$($script:port)"
        $cfg = Invoke-RestMethod "$base/api/auth/config"
        $index = (Invoke-WebRequest "$base/" -UseBasicParsing).Content
        if ($index -notmatch "<div id=`"root`">") { throw "Studio index not served" }
        "auth mode $($cfg.mode); Studio index $($index.Length) bytes"
    } | Out-Null

    Step "screenshot of the app window" {
        Start-Sleep -Seconds 15   # the window navigates from the splash page to the Studio
        Add-Type -AssemblyName System.Windows.Forms, System.Drawing
        $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
        $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
        [System.Drawing.Graphics]::FromImage($bmp).CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
        $bmp.Save((Join-Path $Out "app.png"), [System.Drawing.Imaging.ImageFormat]::Png)
        "$($b.Width)x$($b.Height)"
    } | Out-Null
}

Step "CPU engine with the installed Python: fit, predict, evaluate" {
    $py = Join-Path $home_ "venvs\app\Scripts\python.exe"
    if (-not (Test-Path $py)) { throw "no app Python at $py" }
    $work = Join-Path $Out "cli"; New-Item -ItemType Directory -Force -Path $work | Out-Null
    $env:PYTHONPATH = $script:appRoot; $env:VIXANA_HOME = $home_; $env:PYTHONIOENCODING = "utf-8"
    Push-Location $script:appRoot
    try {
        & $py -c "from sklearn.datasets import load_breast_cancer as l; import sys; d=l(as_frame=True).frame; d.sample(frac=0.8,random_state=0).to_csv(sys.argv[1],index=False); d.drop(d.sample(frac=0.8,random_state=0).index).to_csv(sys.argv[2],index=False)" `
            (Join-Path $work "train.csv") (Join-Path $work "test.csv")
        & $py -m vixana_cli fit (Join-Path $work "train.csv") -t target --time 90s --engine cpu -o (Join-Path $work "cancer.vixana") --json *> (Join-Path $work "fit.log")
        if ($LASTEXITCODE -ne 0) { throw "fit exit $LASTEXITCODE (see cli/fit.log)" }
        & $py -m vixana_cli predict (Join-Path $work "cancer.vixana") (Join-Path $work "test.csv") -o (Join-Path $work "pred.csv") *> (Join-Path $work "predict.log")
        if ($LASTEXITCODE -ne 0) { throw "predict exit $LASTEXITCODE" }
        $ev = & $py -m vixana_cli evaluate (Join-Path $work "cancer.vixana") (Join-Path $work "test.csv") --json 2> (Join-Path $work "evaluate.err")
        if ($LASTEXITCODE -ne 0) { throw "evaluate exit $LASTEXITCODE" }
        $ev | Set-Content (Join-Path $work "evaluate.json")
        "breast cancer 455/114 rows, 90 s: " + (($ev | Out-String) -replace "\s+", " ").Trim()
    } finally { Pop-Location }
} | Out-Null

if ($script:proc -and -not $script:proc.HasExited) {
    # Since 6.6.0 closing the window keeps the tray icon and the backend running by default (background mode, for
    # notebooks, automations and AI runs; Quit in the tray ends everything). Here background mode is switched off,
    # as a user can do in desktop.json, so that closing the window must stop the app and its backend.
    Step "closing the app with background mode off stops the backend" {
        '{"keep_running": false}' | Set-Content -Path (Join-Path $home_ "desktop.json") -Encoding ascii
        $backend = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*backend.serve*" }
        $script:proc.CloseMainWindow() | Out-Null
        if (-not $script:proc.WaitForExit(20000)) { Stop-Process -Id $script:proc.Id -Force; Note "  (window close did not exit the app in 20 s; stopped it)" }
        Start-Sleep -Seconds 6
        $left = $backend | Where-Object { Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }
        if ($left) { throw "backend still running: $($left.ProcessId -join ', ')" }
        "$(@($backend).Count) backend process(es) gone"
    } | Out-Null
}

Copy-Item $log (Join-Path $Out "desktop-backend.log") -ErrorAction SilentlyContinue

Step "uninstaller removes the program, keeps user data" {
    $un = Join-Path $inst "uninstall.exe"
    $p = Start-Process $un -ArgumentList "/S" -Wait -PassThru
    Start-Sleep -Seconds 5   # NSIS uninstallers hand off to a copy in %TEMP%
    if (Test-Path $script:exe.FullName) { throw "program still there" }
    if (-not (Test-Path (Join-Path $home_ "venvs"))) { throw "user data removed too" }
    "exit $($p.ExitCode); data kept in $home_"
} | Out-Null

Step "MSI installs and uninstalls silently" {
    if (-not $msi) { throw "no .msi in $Bundle" }
    $p = Start-Process msiexec -ArgumentList "/i `"$($msi.FullName)`" /qn /l*v `"$Out\msi-install.log`"" -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "install exit $($p.ExitCode)" }
    # Windows Installer reuses a folder an earlier install registered, so look where the log says it installed
    $dir = (Select-String -Path "$Out\msi-install.log" -Encoding unicode -Pattern "INSTALLDIR property\. Its value is '([^']+)'" |
        Select-Object -Last 1).Matches.Groups[1].Value
    $dirs = @($dir, "$env:ProgramFiles\Vixana") | Where-Object { $_ -and (Test-Path $_) }
    $installed = $dirs | ForEach-Object { Get-ChildItem $_ -Filter "*.exe" -ErrorAction SilentlyContinue } |
        Where-Object { $_.Name -notlike "uninstall*" } | Select-Object -First 1
    if (-not $installed) { throw "no program in $dir or $env:ProgramFiles\Vixana" }
    $p = Start-Process msiexec -ArgumentList "/x `"$($msi.FullName)`" /qn" -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "uninstall exit $($p.ExitCode)" }
    "$($msi.Name) ($([math]::Round($msi.Length / 1MB)) MB) -> $($installed.FullName), removed"
} | Out-Null

Save-Report
if ($failed) { exit 1 }
