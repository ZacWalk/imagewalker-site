# ImageWalker Site

Home of the ImageWalker Collection, five versions of the Windows photo browser and viewer.

Live at [imagewalker.com](https://imagewalker.com).

![imagewalker.com](screenshot.png)

The versions page uses the same captures as the
[ImageWalker README](https://github.com/ZacWalk/imagewalker#screenshots).
When refreshing them, copy the screenshots from ImageWalker's `docs/screenshots`
to `web/static/screenshots`.

Run locally with `.\dd.ps1 run`. The page supports narrow screens and keyboard
navigation; image dimensions reserve layout space, and the stylesheet URL is
fingerprinted so cached styles cannot outlive a deployment.
`/about` and the legacy `/about.html` link to the About section on the archive page.

Run the page, SEO and download checks:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s test -q
```

### Collection downloads

Run `.\tools\stage-release.ps1 -ReleaseDirectory <signed-build-output>` with
the output of ImageWalker's release script. It checks the hashes and setup
signature and stages the installer and portable ZIP under one versioned
download path. The page shows the download links only when the release manifest
is staged. Link to the exact source release in the
[ImageWalker repository](https://github.com/ZacWalk/imagewalker)
before publishing. Report software problems through
[GitHub Issues](https://github.com/ZacWalk/imagewalker/issues).

The Collection files are deployment inputs, not committed binaries. Stage
them in the checkout used to deploy. After testing locally, verify that
the release manifest and both downloads are included in the deployment
from `web`. Assign a new Collection version for any replacement rather than
overwriting an existing download URL. App Engine accepts at most 32 MB per
static file.