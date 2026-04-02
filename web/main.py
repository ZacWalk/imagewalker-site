from flask import Flask, render_template, send_from_directory
import os

app = Flask(__name__, static_folder="static", static_url_path="/static")

_IS_PROD = os.getenv("GAE_ENV", "").startswith("standard")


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
    return render_template("index.html")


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
    return "Not Found", 404


if __name__ == "__main__":
    # Local dev only. In production App Engine serves `app` via gunicorn
    # (see app.yaml) and never executes this block.
    app.run(port=8081, host="localhost", debug=True)
