from flask import Flask, redirect, render_template, request, send_from_directory
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit
import os

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.jinja_env.globals["stylesheet_version"] = hashlib.sha256(
    (Path(app.root_path) / "static" / "iw.css").read_bytes()
).hexdigest()[:12]

_IS_PROD = os.getenv("GAE_ENV", "").startswith("standard")

CANONICAL_ORIGIN = "https://imagewalker.com"
_CANONICAL_HOST = urlsplit(CANONICAL_ORIGIN).hostname
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0"}
# The GitHub releases the downloads point at, as tools/sync-releases.ps1 writes them.
_RELEASES = Path(app.root_path) / "releases.json"
_RELEASE_DOWNLOAD = (
    "https://github.com/ZacWalk/imagewalker/releases/download/{tag}/{name}"
)
_PRODUCTS = ("3.0", "legacy")


@app.before_request
def _redirect_to_canonical_host():
    """301 every other host (www.imagewalker.com, *.appspot.com) to imagewalker.com.

    Otherwise search engines crawl each host as a separate copy of the site.
    Paths with their own app.yaml handlers (/static, robots, sitemap) never reach this hook.
    """
    host = (request.host or "").split(":")[0].lower()
    if not host or host == _CANONICAL_HOST or host in _LOCAL_HOSTS:
        return None
    path = request.full_path if request.query_string else request.path
    return redirect(CANONICAL_ORIGIN + path, code=301)


@app.after_request
def _security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy",
        "geolocation=(), microphone=(), camera=(), payment=()",
    )
    if _IS_PROD:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


def _releases():
    if not _RELEASES.is_file():
        return {}
    return json.loads(_RELEASES.read_text(encoding="utf-8"))


def _downloads(releases):
    """Each published product with its setup and ZIP, linked through /download."""
    downloads = []
    for key in _PRODUCTS:
        release = releases.get(key)
        if not release:
            continue
        product = {"key": key, "version": release["version"]}
        for name, details in release["files"].items():
            product["setup" if name.endswith(".exe") else "zip"] = {
                "href": f"/download/{name}",
                "megabytes": f"{details['bytes'] / 1_000_000:.1f}",
            }
        downloads.append(product)
    return downloads


@app.route("/")
def index():
    return render_template("index.html", downloads=_downloads(_releases()))


@app.get("/download/<name>")
def download(name):
    """Send a stable imagewalker.com download link to the current GitHub release asset."""
    for release in _releases().values():
        if name in release["files"]:
            return redirect(
                _RELEASE_DOWNLOAD.format(tag=release["tag"], name=name), code=302
            )
    return "Not Found", 404


@app.get("/static/collection/<path:filename>")
def retired_collection(filename):
    """The Collection, 3.0.0.4 to 3.0.0.7, is now ImageWalker 3.0 and the Legacy Collection.

    app.yaml routes these paths here ahead of its static handler.
    """
    return redirect("/#downloads", code=301)


@app.get("/about")
@app.get("/about.html")
def about():
    return redirect("/#about", code=301)


@app.route("/favicon.ico")
def favicon():
    return send_from_directory(
        app.static_folder, "favicon.svg", mimetype="image/svg+xml"
    )


@app.route("/robots.txt")
def robots_txt():
    return send_from_directory(app.static_folder, "robots.txt", mimetype="text/plain")


@app.route("/sitemap.xml")
def sitemap_xml():
    return send_from_directory(
        app.static_folder, "sitemap.xml", mimetype="application/xml"
    )


@app.route("/<path:filename>")
def serve_static(filename):
    """Serve static files from root URL for legacy compatibility."""
    static_dir = os.path.join(app.root_path, "static")
    if os.path.exists(os.path.join(static_dir, filename)):
        return send_from_directory(static_dir, filename)
    if filename.endswith(".html"):
        # Other pages of the old static site (index.html, download.html, ...)
        # are all covered by the single home page now.
        return redirect("/", code=301)
    return "Not Found", 404


if __name__ == "__main__":
    # Local dev only. In production App Engine serves `app` via gunicorn
    # (see app.yaml) and never executes this block.
    app.run(port=8081, host="localhost", debug=True)
