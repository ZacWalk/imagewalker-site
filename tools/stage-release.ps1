#requires -Version 7.4
param(
    [Parameter(Mandatory)]
    [string]$ReleaseDirectory
)

$ErrorActionPreference = 'Stop'
$release = (Resolve-Path -LiteralPath $ReleaseDirectory).Path
$manifest = Join-Path $release 'imagewalker-release.json'
$metadata = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json
if ($metadata.version -cnotmatch '^\d+\.\d+\.\d+\.\d+$') { throw 'Invalid collection version.' }

$names = 'imagewalker-setup.exe', 'imagewalker-portable.zip'
foreach ($name in $names) {
    $path = Join-Path $release $name
    $file = Get-Item -LiteralPath $path
    $expected = $metadata.files.$name
    if ($file.Length -le 0 -or $file.Length -gt 32000000 -or $file.Length -ne $expected.bytes -or
        (Get-FileHash -LiteralPath $path).Hash -ne $expected.sha256) {
        throw "Size or SHA-256 mismatch: $name"
    }
}
$signature = Get-AuthenticodeSignature -LiteralPath (Join-Path $release $names[0])
if ($signature.Status -ne 'Valid' -or -not $signature.TimeStamperCertificate) {
    throw 'The installer requires a valid timestamped signature.'
}

$web = Join-Path (Split-Path $PSScriptRoot) 'web'
$target = Join-Path $web "static\collection\$($metadata.version)"
if (Test-Path -LiteralPath $target) { throw "This collection version is already staged: $target" }
$null = New-Item -ItemType Directory -Path $target
foreach ($name in $names) {
    Copy-Item -LiteralPath (Join-Path $release $name) -Destination $target
}
# The app reads this file; App Engine serves the downloads from the static handler.
$pending = Join-Path $web "imagewalker-release.$([guid]::NewGuid().ToString('N')).tmp"
Copy-Item -LiteralPath $manifest -Destination $pending
[IO.File]::Move($pending, (Join-Path $web 'imagewalker-release.json'), $true)
Write-Host "Staged ImageWalker $($metadata.version). Nothing was deployed."
