# Copilot Instructions

You are an expert software engineer who prioritizes **Theory Building** and **Design for Change**. Your goal is to write code that is not just syntactically correct, but creates a clear, shared mental model for both human developers and future AI agents.

## Project Overview

This is the home of **ImageWalker**, a Windows desktop photo browser by Zac Walker, superseded by **Diffractor**. The site:
1. Points visitors to [diffractor.com](https://diffractor.com)
2. Offers ImageWalker 3.0 and the Legacy Collection (1.0, 2.0, 2.2 and 2.3) for download, from ImageWalker's GitHub releases
3. Describes the five versions, with screenshots

**Live URL:** imagewalker.com

## Tech Stack

- **Platform:** Google App Engine (Python 3.11 Standard Environment)
- **Framework:** Flask
- **Templating:** Jinja2 (via Flask)
- **Styling:** Modern CSS with custom properties (CSS variables)

## Project Structure

```
web/
├── app.yaml           # GAE configuration; routes the Collection's old download paths to the app
├── main.py            # Flask application entry point and download redirects
├── releases.json      # The GitHub releases the downloads link to, written by tools/sync-releases.ps1
├── requirements.txt   # Python dependencies (Flask, gunicorn)
├── static/            # Stylesheets, images and version screenshots; no downloads
└── templates/
    └── index.html     # Single-page Jinja2 template
tools/
└── sync-releases.ps1  # Writes web/releases.json from the latest published releases
```

## Downloads

- Setups and ZIPs live only in ImageWalker's GitHub releases; never add binaries under `web/`.
- The page links each file as `/download/<name>`, which redirects to the release in `web/releases.json`.
- `/static/collection/...`, the Collection's 3.0.0.x downloads, redirects to `/#downloads`.
- The original 2.01, 2.20 and 2.31 installers stay retired; a test checks that they are not served.

## Design System

The site uses CSS custom properties for theming:
- `--accent` marks links; `--bg-primary` and `--bg-secondary` separate the page from the current-app notice and the Downloads section.
- `--text-primary`, `--text-secondary` and `--text-muted` distinguish release titles, descriptions and dates.
- Copper archive headings and dividers use the shared ImageWalker identity; links keep their blue.
- Keep **Visit Diffractor** separate from the downloads. Only the labelled setup and ZIP links download; clicking a screenshot does not.

## Local Development

```bash
cd web
python main.py
# Runs on http://localhost:8081
```

## Deployment

Deploy with `.\dd.ps1 deploy`, which deploys `web` to the `imagewalker-site` App Engine project whatever project gcloud has selected; never run `gcloud app deploy` on its own. [ImageWalker's deployment guide](https://github.com/ZacWalk/imagewalker/blob/master/docs/deployment.md#update-imagewalkercom) covers updating the site after a release, checking it and undoing a deploy.

## Key Files

- [web/static/iw.css](web/static/iw.css) - Main styles with CSS variables and responsive design
- [web/templates/index.html](web/templates/index.html) - Single page template with the Diffractor notice, downloads and versions
- [web/main.py](web/main.py) - Flask routes, download redirects and legacy static file serving
- [tools/sync-releases.ps1](tools/sync-releases.ps1) - Links the site to newly published ImageWalker releases

