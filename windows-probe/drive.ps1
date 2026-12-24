param([string]$Mod, [string]$Name, [string]$Theme)
$ErrorActionPreference = 'Stop'
$out = "$env:GITHUB_WORKSPACE\out"
New-Item -ItemType Directory -Force $out, C:\box\work | Out-Null
Import-Module Appx -UseWindowsPowerShell -WarningAction SilentlyContinue
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class Win {
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr window, int how);
    [DllImport("user32.dll")] public static extern bool MoveWindow(IntPtr window, int x, int y, int width, int height, bool repaint);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint flags, uint x, uint y, uint data, UIntPtr extra);
}
'@
[Win]::SetProcessDPIAware() | Out-Null
try { Set-DisplayResolution -Width 1920 -Height 1080 -Force } catch { "display: $_" }
Start-Sleep 2
"screen: $([System.Windows.Forms.Screen]::PrimaryScreen.Bounds)"

function Save-Json($path, $content) {
    New-Item -ItemType Directory -Force (Split-Path $path) | Out-Null
    [IO.File]::WriteAllText($path, (ConvertTo-Json -InputObject $content -Depth 20 -Compress))
}
function Save-Screen($label) {
    $bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $picture = [System.Drawing.Bitmap]::new($bounds.Width, $bounds.Height)
    $canvas = [System.Drawing.Graphics]::FromImage($picture)
    $canvas.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
    $picture.Save("$out\$Name-$Theme-$label.png", [System.Drawing.Imaging.ImageFormat]::Png)
    $canvas.Dispose()
    $picture.Dispose()
}

$appData = "$env:LOCALAPPDATA\Claude-3p"
$settings = [guid]::NewGuid().ToString()
Save-Json "$appData\claude_desktop_config.json" @{ deploymentMode = '3p' }
Save-Json "$appData\config.json" @{ userThemeMode = $Theme }
Save-Json "$appData\configLibrary\_meta.json" @{ appliedId = $settings; entries = @(@{ id = $settings; name = 'capture' }) }
Save-Json "$appData\configLibrary\$settings.json" @{
    inferenceProvider = 'gateway'; inferenceGatewayBaseUrl = 'http://127.0.0.1:9'; inferenceGatewayApiKey = 'placeholder'; inferenceModels = @('claude-sonnet-5')
    disableAutoUpdates = $true; disableEssentialTelemetry = $true; disableNonessentialTelemetry = $true; disableNonessentialServices = $true
}

$market = 'C:\box\market'
New-Item -ItemType Directory -Force $market | Out-Null
Copy-Item -Recurse $Mod "$market\mod"
Copy-Item -Recurse "$PSScriptRoot\observer" "$market\observer"
$plugin = (Get-Content -Raw "$market\mod\.claude-plugin\plugin.json" | ConvertFrom-Json).name
$calls = if ($Name -eq 'probe') { '[]' } else { Get-Content -Raw "$PSScriptRoot\calls.json" }
$held = [ordered]@{ DENIED_FILE = 'C:/box/denied.txt'; EDGE_COLOR = '#ff00aa'; MOD = $plugin; TREE_FILE = 'C:/box/tree.json' }
$lines = @("export const CALLS = $calls") + ($held.Keys | ForEach-Object { "export const $_ = $(ConvertTo-Json $held[$_])" })
[IO.File]::WriteAllText("$market\observer\hooks\run.ts", ($lines -join "`n") + "`n")
Save-Json "$market\.claude-plugin\marketplace.json" @{ name = 'capture'; owner = @{ name = 'local' }; plugins = @(@{ name = 'desktop-observer'; source = './observer' }, @{ name = $plugin; source = './mod' }) }
claude --version
claude plugin marketplace add $market
claude plugin install 'desktop-observer@capture'
claude plugin install "$plugin@capture"
claude plugin list

$package = Get-AppxPackage Claude
$exe = Join-Path $package.InstallLocation 'app\claude.exe'
$log = "$appData\logs\main.log"
$link = 'claude://code/new?folder=C%3A%5Cbox%5Cwork&q=hello'
"starting $($package.Version) from $exe"
Start-Process $exe -ArgumentList $link

function Get-Window { Get-Process claude -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1 }
function Get-Engine {
    if (Test-Path $log) { ([regex]'session spawn on [a-z_]+:([0-9.]+)').Match((Get-Content -Raw $log)).Groups[1].Value }
}
function Set-Place {
    $window = Get-Window
    if (-not $window) { return }
    [Win]::ShowWindow($window.MainWindowHandle, 9) | Out-Null
    [Win]::MoveWindow($window.MainWindowHandle, 0, 0, 1400, 1000, $true) | Out-Null
    [Win]::SetForegroundWindow($window.MainWindowHandle) | Out-Null
}
function Send($keys) { try { [System.Windows.Forms.SendKeys]::SendWait($keys) } catch { "send ${keys}: $_" } }
function Click($x, $y) {
    [Win]::SetCursorPos($x, $y) | Out-Null
    [Win]::mouse_event(2, 0, 0, 0, [UIntPtr]::Zero)
    [Win]::mouse_event(4, 0, 0, 0, [UIntPtr]::Zero)
}

$deadline = (Get-Date).AddSeconds(120)
while (-not (Get-Window) -and (Get-Date) -lt $deadline) { Start-Sleep 1 }
$window = Get-Window
"window: $($window.MainWindowTitle) $($window.MainWindowHandle)"
Start-Sleep 20
Set-Place
Start-Sleep 5
Save-Screen '0-open'
$steps = @({ Send '{TAB}'; Send '{ENTER}' }, { Send '{ENTER}' }, { Click 850 937; Send '{ENTER}' }, { Send '{ENTER}' })
$at = 0
foreach ($step in $steps) {
    if (Get-Engine) { break }
    $at += 1
    Set-Place
    & $step
    Start-Sleep 12
    Save-Screen "$at-step"
    "step ${at}: engine '$(Get-Engine)'"
}
$deadline = (Get-Date).AddSeconds(120)
while (-not (Get-Engine) -and (Get-Date) -lt $deadline) { Start-Sleep 1 }
"engine: $(Get-Engine)"
[Win]::SetCursorPos(1800, 1000) | Out-Null
Start-Sleep 25
Set-Place
Start-Sleep 3
Save-Screen 'final'
$ErrorActionPreference = 'Continue'
foreach ($file in 'C:\box\tree.json', 'C:\box\denied.txt') {
    if (Test-Path $file) { Copy-Item $file "$out\$Name-$Theme-$(Split-Path -Leaf $file)" } else { "absent: $file" }
}
if (Test-Path "$appData\logs") { Copy-Item -Recurse "$appData\logs" "$out\logs" }
Get-ChildItem $appData, "$env:LOCALAPPDATA\Packages\$($package.PackageFamilyName)", "$env:APPDATA\Claude*" -ErrorAction SilentlyContinue | Select-Object FullName | Out-String -Width 200 | Tee-Object "$out\folders.txt"
Get-Process claude -ErrorAction SilentlyContinue | Select-Object Id, MainWindowTitle, Path | Out-String -Width 200
exit 0
