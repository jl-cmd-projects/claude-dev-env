param([string]$Name, [string]$Theme)
$ErrorActionPreference = 'Stop'
$appData = "$env:LOCALAPPDATA\Claude-3p"
$log = "$appData\logs\main.log"
$market = 'C:\box\market'
$tree = 'C:\box\tree.json'
$picture = 'C:\box\window.png'
$settings = [guid]::NewGuid().ToString()
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class Win {
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll")] public static extern bool MoveWindow(IntPtr window, int x, int y, int width, int height, bool repaint);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
}
'@

function Save-Json($path, $content) {
    New-Item -ItemType Directory -Force (Split-Path $path) | Out-Null
    [IO.File]::WriteAllText($path, (ConvertTo-Json -InputObject $content -Depth 20 -Compress))
}
function Get-Window { (Get-Process claude -ErrorAction SilentlyContinue | Where-Object MainWindowHandle -ne 0 | Select-Object -First 1).MainWindowHandle }
function Get-Engine { if (Test-Path $log) { ([regex]'session spawn on [a-z_]+:([0-9.]+)').Match((Get-Content -Raw $log)).Groups[1].Value } }
function Send($keys) {
    [Win]::SetForegroundWindow((Get-Window)) | Out-Null
    [System.Windows.Forms.SendKeys]::SendWait($keys)
}
function Write-File($label, $path) {
    $text = [Convert]::ToBase64String([IO.File]::ReadAllBytes($path))
    "FILE-BEGIN $label"
    for ($from = 0; $from -lt $text.Length; $from += 4000) { "FILE-PART $($text.Substring($from, [Math]::Min(4000, $text.Length - $from)))" }
    "FILE-END $label"
}

[Win]::SetProcessDPIAware() | Out-Null
Set-DisplayResolution -Width 1920 -Height 1080 -Force | Out-Null
Save-Json "$appData\claude_desktop_config.json" @{ deploymentMode = '3p' }
Save-Json "$appData\config.json" @{ userThemeMode = $Theme }
Save-Json "$appData\configLibrary\_meta.json" @{ appliedId = $settings; entries = @(@{ id = $settings; name = 'capture' }) }
Save-Json "$appData\configLibrary\$settings.json" @{
    inferenceProvider = 'gateway'; inferenceGatewayBaseUrl = 'http://127.0.0.1:9'; inferenceGatewayApiKey = 'placeholder'; inferenceModels = @('claude-sonnet-5')
    disableAutoUpdates = $true; disableEssentialTelemetry = $true; disableNonessentialTelemetry = $true; disableNonessentialServices = $true
}

New-Item -ItemType Directory -Force $market, C:\box\work | Out-Null
Copy-Item -Recurse C:\mod "$market\mod"
Copy-Item -Recurse "$PSScriptRoot\observer" "$market\observer"
$plugin = (Get-Content -Raw "$market\mod\.claude-plugin\plugin.json" | ConvertFrom-Json).name
$calls = if ($Name -eq 'probe') { '[]' } else { Get-Content -Raw "$PSScriptRoot\calls.json" }
$held = "export const CALLS = $calls`nexport const MOD = '$plugin'`nexport const DENIED_FILE = 'C:/box/denied.txt'`nexport const EDGE_COLOR = '#ff00aa'`nexport const TREE_FILE = 'C:/box/tree.json'`n"
[IO.File]::WriteAllText("$market\observer\hooks\run.ts", $held)
Save-Json "$market\.claude-plugin\marketplace.json" @{ name = 'capture'; owner = @{ name = 'local' }; plugins = @(@{ name = 'desktop-observer'; source = './observer' }, @{ name = $plugin; source = './mod' }) }
claude plugin marketplace add $market
claude plugin install 'desktop-observer@capture'
claude plugin install "$plugin@capture"

$latest = curl.exe -fsS https://api.anthropic.com/api/desktop/win32/x64/msix/latest | ConvertFrom-Json
curl.exe -fsS -o C:\box\Claude.msix $latest.url
Import-Module Appx -UseWindowsPowerShell -WarningAction SilentlyContinue
Add-AppxPackage -Path C:\box\Claude.msix
$package = Get-AppxPackage Claude
"app: $($package.Version) $($package.PackageFullName)"
Start-Process "$($package.InstallLocation)\app\claude.exe" -ArgumentList 'claude://code/new?folder=C%3A%5Cbox%5Cwork&q=hello'
while (-not (Get-Window)) { Start-Sleep 1 }
Start-Sleep 15
[Win]::MoveWindow((Get-Window), 0, 0, 1400, 1000, $true) | Out-Null
[Win]::SetCursorPos(1800, 1000) | Out-Null
Send '{TAB}{ENTER}'
Start-Sleep 10
Send '{ENTER}'
while (-not (Get-Engine)) { Start-Sleep 1 }
"engine: $(Get-Engine)"
Start-Sleep 25
$image = [System.Drawing.Bitmap]::new(1400, 1000)
[System.Drawing.Graphics]::FromImage($image).CopyFromScreen(0, 0, 0, 0, $image.Size)
$image.Save($picture, [System.Drawing.Imaging.ImageFormat]::Png)
Write-File "$Name-$Theme.png" $picture
if (Test-Path C:\box\denied.txt) { Get-Content C:\box\denied.txt }
Write-File "$Name-$Theme.json" $tree
