# ImageWalker Site

Home of ImageWalker, the Windows photo browser and viewer: ImageWalker 3.0 and
the Legacy Collection of 1.0 to 2.3.

Live at [imagewalker.com](https://imagewalker.com).

![imagewalker.com](screenshot.png)

The versions page uses the same captures as the
[ImageWalker README](https://github.com/ZacWalk/imagewalker#screenshots).
When refreshing them, copy the screenshots from ImageWalker's `docs/screenshots`
to `web/static/screenshots`.

Run locally with `.\dd.ps1 run` (serves `http://localhost:8081`). The page
supports narrow screens and keyboard navigation; image dimensions reserve layout
space, and the stylesheet URL is fingerprinted so cached styles cannot outlive a
deployment. `/about` and the legacy `/about.html` link to the About section on
the archive page, `/health` answers `ok` for uptime checks, and unknown paths
render custom error pages.

Run the page, SEO, update-check and download tests or check formatting:

```powershell
.\dd.ps1 test
.\dd.ps1 format --check
```

### Downloads and update checks

The Windows setups, portable ZIPs and Debian `.deb` packages are ImageWalker's
[GitHub releases](https://github.com/ZacWalk/imagewalker/releases), which the
site never hosts. `/ver` answers ImageWalker 3.0's update check against the
published `3.0` version in `web/releases.json` (forwarding check-in metrics to
`diffractor.com/ver/imagewalker` in production), and `/imagewalker-3.0-setup.exe`
redirects the in-app updater to the current setup asset. After a release, update
the site as
[ImageWalker's deployment guide](https://github.com/ZacWalk/imagewalker/blob/master/docs/deployment.md#update-imagewalkercom)
describes: `.\tools\sync-releases.ps1` writes `web/releases.json` from the
latest releases; commit it, then deploy with `.\dd.ps1 deploy`. Report software
problems through [GitHub Issues](https://github.com/ZacWalk/imagewalker/issues).