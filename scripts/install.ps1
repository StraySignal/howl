<#
.SYNOPSIS
  Howl installer for Windows. Safe to re-run.

.DESCRIPTION
  Installs git (only if needed), ffmpeg and uv with winget when they are missing (asking first), picks the right
  PyTorch build for the hardware (NVIDIA GPU with driver 525+ -> cu124, otherwise cpu), installs Howl with uv, then
  runs `howl setup`.

.PARAMETER Source
  Where Howl comes from: a git+https:// URL (default), a source folder, or a .zip / .tar.gz of one.
  For a private GitHub repo, Git Credential Manager (installed with Git for Windows) asks you to sign in.

.PARAMETER Torch
  auto (detect, default), cpu or gpu.

.PARAMETER DryRun
  Show what would happen and change nothing.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -DryRun
  powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Source C:\src\howl
#>
param(
  [string]$Source = $(if ($env:HOWL_SOURCE) { $env:HOWL_SOURCE } else { "git+https://github.com/StraySignal/howl" }),
  [ValidateSet("auto", "cpu", "gpu")][string]$Torch = "auto",
  [switch]$Yes,
  [switch]$DryRun,
  [switch]$NoSetup
)

$ErrorActionPreference = "Stop"
$MinNvidiaDriver = 525

function Say($msg) { Write-Host $msg }
function Have($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Confirm-Step($question) {
  if ($Yes) { return $true }
  $answer = Read-Host "$question [Y/n]"
  return ($answer -eq "" -or $answer -match "^(y|yes)$")
}
function Invoke-Step([scriptblock]$Action, [string]$Shown) {
  if ($DryRun) { Say "  [dry run] $Shown" } else { & $Action }
}
function Update-SessionPath {
  # winget installs add to the PATH of NEW shells; pick the change up in this one too
  $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
  $user = [Environment]::GetEnvironmentVariable("Path", "User")
  $env:Path = "$machine;$user"
}

Say "Howl installer (Windows)"
if ($DryRun) { Say "(dry run: nothing will be changed)" }

# ---- winget ------------------------------------------------------------------------------------
$needsWinget = -not ((Have "ffmpeg") -and (Have "ffplay") -and (Have "uv") -and ((Have "git") -or -not $Source.StartsWith("git+")))
if ($needsWinget -and -not (Have "winget")) {
  throw "winget isn't available. Install 'App Installer' from the Microsoft Store (or install ffmpeg, uv and git yourself) and re-run."
}

function Install-WithWinget($id, $what) {
  Say "$what is missing. This will run: winget install --id $id -e"
  if (Confirm-Step "Install $what?") {
    Invoke-Step { winget install --id $id -e --accept-package-agreements --accept-source-agreements } "winget install --id $id -e"
  } else { Say "skipping $what" }
}

# ---- 1. git (only when installing from a git URL) -----------------------------------------------
if ($Source.StartsWith("git+")) {
  if (Have "git") { Say "git: found" } else { Install-WithWinget "Git.Git" "git" }
}

# ---- 2. ffmpeg ----------------------------------------------------------------------------------
if ((Have "ffmpeg") -and (Have "ffplay")) { Say "ffmpeg and ffplay: found" } else { Install-WithWinget "Gyan.FFmpeg" "ffmpeg (includes ffplay)" }

# ---- 3. uv --------------------------------------------------------------------------------------
if (Have "uv") { Say "uv: found ($(uv --version))" } else { Install-WithWinget "astral-sh.uv" "uv (a Python package manager)" }
if (-not $DryRun) { Update-SessionPath }

# ---- 4. which PyTorch build ---------------------------------------------------------------------
$extra = "cpu"
if ($Torch -eq "gpu") { $extra = "cu124"; Say "PyTorch build: cu124 (chosen on the command line)" }
elseif ($Torch -eq "cpu") { Say "PyTorch build: cpu (chosen on the command line)" }
else {
  $why = "no NVIDIA GPU found"
  if (Have "nvidia-smi") {
    $driver = (nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>$null | Select-Object -First 1)
    $gpu = (nvidia-smi --query-gpu=name --format=csv,noheader 2>$null | Select-Object -First 1)
    if ($driver -and ([int]($driver.Split(".")[0]) -ge $MinNvidiaDriver)) { $extra = "cu124"; $why = "found $gpu (driver $driver)" }
    elseif ($gpu) { $why = "found $gpu, but its driver ($driver) is older than $MinNvidiaDriver; update the NVIDIA driver to use the GPU" }
  }
  Say "PyTorch build: $extra ($why)"
}

# ---- 5. install Howl ----------------------------------------------------------------------------
if ($Source.StartsWith("git+")) {
  $spec = "howl[$extra] @ $Source"
} elseif ($Source -match "\.(zip|tar\.gz|tgz)$") {
  if (-not (Test-Path $Source)) { throw "no such file: $Source" }
  $dest = Join-Path $env:LOCALAPPDATA "howl\src"
  Say "unpacking $Source into $dest"
  Invoke-Step { New-Item -ItemType Directory -Force -Path $dest | Out-Null; tar -xf $Source -C $dest } "tar -xf $Source -C $dest"
  $top = if ($DryRun) { "howl" } else { (Get-ChildItem $dest | Sort-Object LastWriteTime -Descending | Select-Object -First 1).Name }
  $spec = "$(Join-Path $dest $top)[$extra]"
} else {
  if (-not (Test-Path $Source -PathType Container)) { throw "source not found: $Source (a folder, a .zip/.tar.gz, or a git+ URL)" }
  $spec = "$((Resolve-Path $Source).Path)[$extra]"
}
Say "Installing Howl: uv tool install --force `"$spec`""
Say "(a first install downloads around 1.5-4 GB of Python packages)"
Invoke-Step { uv tool install --force "$spec"; if ($LASTEXITCODE -ne 0) { throw "uv tool install failed (exit code $LASTEXITCODE)" } } "uv tool install --force `"$spec`""

# `howl` lives in uv's tool bin dir. If it isn't on the PATH, offer to add it (this edits your user PATH).
$binDir = Join-Path $env:USERPROFILE ".local\bin"
if (-not $env:UV_TOOL_BIN_DIR -and (($env:Path -split ";") -notcontains $binDir)) {
  Say "$binDir isn't on your PATH yet, so a new terminal won't find `howl`."
  if (Confirm-Step "Add it to your user PATH (runs: uv tool update-shell)?") { Invoke-Step { uv tool update-shell } "uv tool update-shell" }
}
if (-not $DryRun) { Update-SessionPath; $env:Path = "$binDir;$env:Path" }

# ---- 6. guided setup ----------------------------------------------------------------------------
if (-not $NoSetup) {
  Say ""; Say "Next: the guided setup (hardware check, Hugging Face login, models, notes export)."
  if ($Yes) { Invoke-Step { howl setup --yes } "howl setup --yes" } else { Invoke-Step { howl setup } "howl setup" }
} else {
  Say ""; Say "Done. Run `howl setup` next (and open a new terminal if `howl` isn't found)."
}
