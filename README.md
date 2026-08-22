# ImageWalker Site

Archived Windows downloads for ImageWalker photo management software (now Diffractor).

Live at [imagewalker.com](https://imagewalker.com).

![imagewalker.com](screenshot.png)

Run locally with `.\dd.ps1 run`. The page supports narrow screens and keyboard
navigation; image dimensions reserve layout space, and the stylesheet URL is
fingerprinted so cached styles cannot outlive a deployment.
`/about` and the legacy `/about.html` link to the About section on the archive page.

Run the page, SEO and archive-download checks:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s test -q
```