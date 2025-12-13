# ImageWalker Site

Legacy website for ImageWalker photo management software (now Diffractor).

## Quick Start

```powershell
.\dd.ps1 run      # Start local dev server
.\dd.ps1 deploy   # Deploy to Google App Engine
```

## Structure

```
imagewalker-site/
├── dd.ps1              # CLI tool
├── .venv/              # Python virtual environment
├── web/                # Web application
│   ├── app.yaml        # GAE configuration
│   ├── main.py         # Flask application
│   ├── requirements.txt
│   ├── static/         # CSS, JS, images, downloads
│   └── templates/      # HTML templates
└── tools/              # Helper scripts (if needed)
```

## Notes

This is a simple static site that redirects users to Diffractor. The Flask app serves:
- `/` - Main index page
- `/static/*` - Static assets (CSS, JS, images, executables)
