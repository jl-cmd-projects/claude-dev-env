$ErrorActionPreference = 'Continue'
$out = "$env:GITHUB_WORKSPACE\out"
New-Item -ItemType Directory -Force $out, C:\dl | Out-Null
Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version, BuildNumber | Format-List | Tee-Object "$out\system.txt"
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    Install-PackageProvider NuGet -Force | Out-Null
    Install-Module Microsoft.WinGet.Client -Force -Repository PSGallery
    Repair-WinGetPackageManager -AllUsers -Latest
}
winget --version
winget source update --disable-interactivity
winget show --id Anthropic.Claude --exact --source winget --versions --accept-source-agreements --disable-interactivity | Tee-Object "$out\winget-versions.txt"
winget show --id Anthropic.Claude --exact --source winget --accept-source-agreements --disable-interactivity | Tee-Object "$out\winget-show.txt"
winget show --id Anthropic.Claude --exact --source winget --version $env:WANTED --accept-source-agreements --disable-interactivity | Tee-Object "$out\winget-show-wanted.txt"
winget download --id Anthropic.Claude --exact --source winget --version $env:WANTED --architecture x64 --download-directory C:\dl --accept-source-agreements --accept-package-agreements --disable-interactivity | Select-Object -Last 8 | Tee-Object "$out\winget-download.txt"
$package = Get-ChildItem C:\dl -Recurse -Filter *.msix | Select-Object -First 1 -ExpandProperty FullName
if (-not $package) {
    $latest = curl.exe -fsS https://api.anthropic.com/api/desktop/win32/x64/msix/latest | ConvertFrom-Json
    "winget gave no msix for $env:WANTED; the installer address serves $($latest.version): $($latest.url)" | Tee-Object "$out\installer-address.txt"
    $package = 'C:\dl\Claude.msix'
    curl.exe -fsS -o $package $latest.url
}
Get-ChildItem C:\dl -Recurse | Select-Object FullName, Length | Format-Table -AutoSize | Out-String -Width 200
Get-AuthenticodeSignature $package | Select-Object Status, @{ n = 'Signer'; e = { $_.SignerCertificate.Subject } } | Format-List | Tee-Object "$out\signature.txt"
Add-AppxPackage -Path $package
Get-AppxPackage Claude | Select-Object Name, Version, PackageFamilyName, InstallLocation, Status | Format-List | Tee-Object "$out\installed.txt"
if (-not (Get-AppxPackage Claude)) { exit 1 }
exit 0
