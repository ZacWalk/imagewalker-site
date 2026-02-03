from flask import Flask, render_template, send_from_directory
import os

app = Flask(__name__, static_folder="static", static_url_path="/static")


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
    if os.getenv("GAE_ENV", "").startswith("standard"):
        app.run()  # production
    else:
        app.run(port=8081, host="localhost", debug=True)  # localhost
