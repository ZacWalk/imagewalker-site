# Copilot Instructions

You are an expert software engineer who prioritizes **Theory Building** and **Design for Change**. Your goal is to write code that is not just syntactically correct, but creates a clear, shared mental model for both human developers and future AI agents.

## Project Overview

This is the home of **ImageWalker**, a photo and video browser by Zac Walker. ImageWalker 3.0 is the minimal sibling of **Diffractor**: the app to use when you don't want the advantages of indexing. The site:
1. Presents ImageWalker 3.0 and offers it for download, from ImageWalker's GitHub releases
2. Compares ImageWalker with Diffractor, minimal or indexed, and links to [diffractor.com](https://diffractor.com)
3. Offers the Legacy Collection (1.0, 2.0, 2.2 and 2.3) and describes the five versions, with screenshots
4. States, at `/legal`, ImageWalker's legal notice, licence and privacy statement: what ImageWalker 3.0 sends over the internet and how to turn it off

**Live URL:** imagewalker.com

## Positioning

- Call ImageWalker 3.0 **minimal**, not light, lite or cut-down. Its difference from Diffractor is the index: ImageWalker shows folders as they are; Diffractor indexes the folders you choose.
- Describe Diffractor by what its index gives (search across the collection, faces, places, duplicates, import and sync). Never call ImageWalker superseded, obsolete or an archive, and don't mention sponsorship.
- Compare only differences that last, such as the index, portability, platforms and languages. A feature both apps have belongs in neither panel.

## Tech Stack

- **Platform:** Google App Engine (Python 3.13 Standard Environment)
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
    ├── index.html     # Home page: ImageWalker 3.0 and its downloads, the comparison with Diffractor, About and the versions
    └── legal.html     # Legal notice, licence and privacy statement
tools/
└── sync-releases.ps1  # Writes web/releases.json from the latest published releases
```

## Downloads

- Setups and ZIPs live only in ImageWalker's GitHub releases; never add binaries under `web/`.
- The page links each file as `/download/<name>`, which redirects to the release in `web/releases.json`.
- Each build of 3.0 has a setup and a ZIP, and the Legacy Collection a ZIP for each build beside its one setup: the 32-bit build's names end in `-x86`, and the page lists them after the 64-bit build's. `/imagewalker-3.0-setup.exe` and `/imagewalker-3.0-setup-x86.exe` serve ImageWalker 3.0's updater.
- `/static/collection/...`, the Collection's 3.0.0.x downloads, redirects to `/#downloads`, the ImageWalker 3.0 download at the top of the page.
- The original 2.01, 2.20 and 2.31 installers stay retired; a test checks that they are not served.

## Design System

The site uses CSS custom properties for theming:
- `--accent` marks links and the outlined download and comparison buttons. `--bg-secondary`, through the shared reading layout's `--reading-surface`, frames the two comparison panels, the Legacy Collection and the versions; the hero and section introductions stay unframed.
- `--text-primary`, `--text-secondary` and `--text-muted` distinguish titles, descriptions, and notes and dates.
- Copper headings and dividers use the shared ImageWalker identity; the Diffractor panel sets `data-site="diffractor"` to take Diffractor's amber. Links keep their blue.
- Keep the Diffractor links, in the hero and the comparison, apart from the download links. Only the labelled setup, ZIP and `.deb` links download; clicking a screenshot opens it.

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
- [web/templates/index.html](web/templates/index.html) - Single page template: the ImageWalker 3.0 hero and downloads, the comparison with Diffractor, About with the Legacy Collection, and the versions
- [web/templates/legal.html](web/templates/legal.html) - Legal notice, licence and privacy statement; when ImageWalker 3.0 changes what it sends (update checks, crash reports) or the options that stop it, change this page with it
- [web/main.py](web/main.py) - Flask routes, download redirects and legacy static file serving
- [tools/sync-releases.ps1](tools/sync-releases.ps1) - Links the site to newly published ImageWalker releases

