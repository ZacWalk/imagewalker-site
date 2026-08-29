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
_COLLECTION_MANIFEST = Path(app.root_path) / "imagewalker-release.json"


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


@app.route("/")
def index():
    # App Engine serves /static separately, so only the staged manifest is read here.
    collection = (
        json.loads(_COLLECTION_MANIFEST.read_text(encoding="utf-8"))
        if _COLLECTION_MANIFEST.is_file()
        else None
    )
    return render_template("index.html", collection=collection)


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
