#requires -Version 7.4
# Writes web/releases.json, which the page's downloads read, from ImageWalker's GitHub releases: the latest
# ImageWalker 3.0 and Legacy Collection releases, or the tags given. Each release must hold the files its
# manifest names, at their sizes.
[CmdletBinding()]
param(
    [string]$Tag30,
    [string]$LegacyTag
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$repository = 'ZacWalk/imagewalker'
$published = gh release list --repo $repository --exclude-drafts --exclude-pre-releases --limit 200 `
    --json tagName,publishedAt | ConvertFrom-Json
function Select-Tag([string]$Given, [string]$Pattern) {
    if ($Given) { return $Given }
    ($published | Where-Object tagName -Match $Pattern | Sort-Object publishedAt -Descending |
        Select-Object -First 1).tagName
}
$tags = [ordered]@{ '3.0' = Select-Tag $Tag30 '^v3\.'; legacy = Select-Tag $LegacyTag '^legacy-' }

$releases = [ordered]@{}
$folder = Join-Path ([IO.Path]::GetTempPath()) "imagewalker-releases-$([guid]::NewGuid().ToString('N'))"
try {
    foreach ($product in $tags.Keys) {
        $tag = $tags[$product]
        if (-not $tag) { throw "ImageWalker has no published $product release." }
        $target = Join-Path $folder $product
        gh release download $tag --repo $repository --pattern imagewalker-release.json --dir $target
        $manifest = Get-Content -LiteralPath (Join-Path $target 'imagewalker-release.json') -Raw |
            ConvertFrom-Json -AsHashtable
        if ($manifest.schema -ne 1 -or $manifest.product -ne $product -or $manifest.tag -ne $tag -or
            -not $manifest.signed) {
            throw "$tag does not hold a signed $product release manifest."
        }
        $assets = @{}
        foreach ($asset in (gh release view $tag --repo $repository --json assets | ConvertFrom-Json).assets) {
            $assets[$asset.name] = $asset.size
            # The Debian package is built on Linux and attached beside what the manifest lists.
            if ($asset.name -like '*.deb' -and -not $manifest.files.ContainsKey($asset.name)) {
                if ($asset.digest -notmatch '^sha256:([0-9a-f]{64})$') { throw "$tag gives no SHA-256 for $($asset.name)." }
                $manifest.files[$asset.name] = [ordered]@{ bytes = $asset.size; sha256 = $Matches[1] }
            }
        }
        foreach ($name in $manifest.files.Keys) {
            if ($assets[$name] -ne $manifest.files[$name].bytes) {
                throw "$tag lacks $name at the size its manifest gives."
            }
        }
        $releases[$product] = $manifest
    }
} finally {
    Remove-Item -LiteralPath $folder -Recurse -Force -ErrorAction SilentlyContinue
}
$web = Join-Path (Split-Path $PSScriptRoot) 'web'
$releases | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $web 'releases.json') -Encoding utf8
Write-Host "Linked ImageWalker $($tags['3.0']) and $($tags.legacy). Nothing was deployed."
