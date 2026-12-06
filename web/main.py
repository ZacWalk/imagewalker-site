from concurrent.futures import ThreadPoolExecutor
from flask import (
    Flask,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
)
import hashlib
import json
from pathlib import Path
import re
import threading
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
import os

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.jinja_env.globals["stylesheet_version"] = hashlib.sha256(
    (Path(app.root_path) / "static" / "iw.css").read_bytes()
).hexdigest()[:12]

_IS_PROD = os.getenv("GAE_ENV", "").startswith("standard")

_CSP = (
    "default-src 'none'; "
    "img-src 'self'; "
    "style-src 'self'; "
    "script-src 'self'; "
    "base-uri 'none'; "
    "form-action 'none'; "
    "frame-ancestors 'self'"
)

CANONICAL_ORIGIN = "https://imagewalker.com"
_CANONICAL_HOST = urlsplit(CANONICAL_ORIGIN).hostname
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0"}
# The GitHub releases the downloads point at, as tools/sync-releases.ps1 writes them.
_RELEASES = Path(app.root_path) / "releases.json"
_RELEASE_DOWNLOAD = (
    "https://github.com/ZacWalk/imagewalker/releases/download/{tag}/{name}"
)
_PRODUCTS = ("3.0", "legacy")
_releases_cache: tuple[Path, int, int, dict] | None = None

_VERSION_RE = re.compile(r"^\d{1,2}\.\d{1,2}\.\d{1,3}(?:\.\d{1,4})?$")
_OS_NAME_RE = re.compile(r"^[A-Za-z0-9 ._+-]{1,32}$")
_ENV_HEX_RE = re.compile(r"^[0-9a-fA-F]{1,16}$")

_DIFFRACTOR_REPORT_URL = "https://diffractor.com/ver/imagewalker"
_REPORT_TIMEOUT_SECONDS = 5
# Wait briefly for the background forward before returning the HTTP response so
# App Engine Standard does not throttle CPU mid-TLS handshake after /ver returns,
# while still capping latency if diffractor.com is slow or unreachable.
_REPORT_WAIT_SECONDS = 1.5
_REPORT_MAX_IN_FLIGHT = 8
_report_slots = threading.BoundedSemaphore(_REPORT_MAX_IN_FLIGHT)
_report_executor = ThreadPoolExecutor(
    max_workers=2, thread_name_prefix="diffractor-report"
)


def _parse_version(value: str | None) -> tuple[int, int, int, int] | None:
    """Parse a 3- or 4-part numeric version string for comparison."""
    if not value or not _VERSION_RE.match(value):
        return None
    parts = [int(part) for part in value.split(".")]
    while len(parts) < 4:
        parts.append(0)
    return (parts[0], parts[1], parts[2], parts[3])


def _diffractor_report_url() -> str | None:
    override = os.getenv("DIFFRACTOR_REPORT_URL")
    if override:
        return override
    return _DIFFRACTOR_REPORT_URL if _IS_PROD else None


def _send_diffractor_report(url: str, payload: dict[str, str]) -> None:
    """POST validated ImageWalker check metrics to diffractor.com."""
    body = urlencode(payload).encode("utf-8")
    req = Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "imagewalker-site",
        },
        method="POST",
    )
    with urlopen(req, timeout=_REPORT_TIMEOUT_SECONDS) as response:
        response.read(256)


def _schedule_diffractor_report(payload: dict[str, str]):
    """Dispatch the diffractor.com report asynchronously without blocking /ver."""
    url = _diffractor_report_url()
    if not url or not payload.get("v"):
        return None
    if not _report_slots.acquire(blocking=False):
        app.logger.warning("dropping diffractor report: in-flight queue full")
        return None

    def _run() -> None:
        try:
            _send_diffractor_report(url, payload)
        except Exception:
            app.logger.warning("diffractor report failed", exc_info=True)
        finally:
            _report_slots.release()

    try:
        return _report_executor.submit(_run)
    except Exception:
        _report_slots.release()
        app.logger.warning("could not schedule diffractor report", exc_info=True)
        return None


@app.before_request
def _redirect_to_canonical_host():
    """301 every other host (www.imagewalker.com, *.appspot.com) to imagewalker.com.

    Otherwise search engines crawl each host as a separate copy of the site.
    Paths with their own app.yaml handlers (/static, robots, sitemap) never reach this hook;
    /health keeps answering on any host for uptime checks.
    """
    host = (request.host or "").split(":")[0].lower()
    if (
        not host
        or host == _CANONICAL_HOST
        or host in _LOCAL_HOSTS
        or request.path == "/health"
    ):
        return None
    path = request.full_path if request.query_string else request.path
    return redirect(
        CANONICAL_ORIGIN + path,
        code=301 if request.method in {"GET", "HEAD"} else 308,
    )


@app.after_request
def _security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Content-Security-Policy", _CSP)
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
    global _releases_cache
    try:
        stat = _RELEASES.stat()
    except OSError:
        return {}
    if (
        _releases_cache is not None
        and _releases_cache[0] == _RELEASES
        and _releases_cache[1] == stat.st_mtime_ns
        and _releases_cache[2] == stat.st_size
    ):
        return _releases_cache[3]
    data = json.loads(_RELEASES.read_text(encoding="utf-8"))
    _releases_cache = (_RELEASES, stat.st_mtime_ns, stat.st_size, data)
    return data


def _downloads(releases):
    """Each published product with its available packages, linked through /download."""
    downloads = []
    for key in _PRODUCTS:
        release = releases.get(key)
        if not release:
            continue
        product = {"key": key, "version": release["version"]}
        for name, details in release.get("files", {}).items():
            kind = {".exe": "setup", ".zip": "zip", ".deb": "deb"}.get(
                Path(name).suffix
            )
            if kind is None:
                continue
            product[kind] = {
                "href": f"/download/{name}",
                "megabytes": f"{details['bytes'] / 1_000_000:.1f}",
            }
        if any(kind in product for kind in ("setup", "zip", "deb")):
            downloads.append(product)
    return downloads


@app.route("/")
def index():
    return render_template("index.html", downloads=_downloads(_releases()))


@app.get("/health")
def health():
    return "ok", 200


@app.get("/ver")
def ver():
    """Check whether a newer ImageWalker 3.0 release is published and forward
    the ping asynchronously to diffractor.com for the admin dashboard.
    """
    client_ver_raw = request.args.get("v")
    first = request.args.get("f")
    os_name = request.args.get("os")
    env = request.args.get("s")

    release = _releases().get("3.0", {})
    current_version = str(release.get("version") or "")
    client_ver = _parse_version(client_ver_raw)
    latest_ver = _parse_version(current_version)

    action = "none"
    if client_ver is not None and latest_ver is not None and client_ver < latest_ver:
        action = "update"

    report_future = None
    if client_ver is not None and client_ver_raw:
        payload: dict[str, str] = {"v": client_ver_raw}
        if first in ("0", "1"):
            payload["f"] = first
        if os_name and _OS_NAME_RE.match(os_name):
            payload["os"] = os_name
        if env and _ENV_HEX_RE.match(env):
            payload["s"] = env
        report_future = _schedule_diffractor_report(payload)

    response = jsonify(
        {
            "current_version": current_version,
            "action": action,
        }
    )
    response.headers["Cache-Control"] = "no-store"

    if report_future is not None:
        try:
            report_future.result(timeout=_REPORT_WAIT_SECONDS)
        except Exception:
            pass

    return response


@app.get("/imagewalker-3.0-setup.exe")
def setup_30_download():
    """Root-level setup redirect for ImageWalker 3.0's in-app updater."""
    return download("imagewalker-3.0-setup.exe")


@app.get("/download/<name>")
def download(name):
    """Send a stable imagewalker.com download link to the current GitHub release asset."""
    for release in _releases().values():
        if name in release["files"]:
            return redirect(
                _RELEASE_DOWNLOAD.format(tag=release["tag"], name=name), code=302
            )
    abort(404)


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
    candidate = os.path.realpath(os.path.join(static_dir, filename))
    static_root = os.path.realpath(static_dir)
    if os.path.commonpath([static_root, candidate]) == static_root and os.path.isfile(
        candidate
    ):
        return send_from_directory(static_dir, filename)
    if filename.endswith(".html"):
        # Other pages of the old static site (index.html, download.html, ...)
        # are all covered by the single home page now.
        return redirect("/", code=301)
    abort(404)


@app.errorhandler(404)
def not_found(_error):
    return (
        render_template(
            "error.html",
            code="404",
            title="Page not found",
            message="That page does not exist on the ImageWalker archive.",
        ),
        404,
    )


@app.errorhandler(500)
def server_error(_error):
    return (
        render_template(
            "error.html",
            code="500",
            title="Something went wrong",
            message="An unexpected error occurred. Try again in a moment.",
        ),
        500,
    )


if __name__ == "__main__":
    # Local dev only. In production App Engine serves `app` via gunicorn
    # (see app.yaml) and never executes this block.
    app.run(port=8081, host="localhost", debug=True)
