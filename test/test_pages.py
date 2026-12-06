import hashlib
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import struct
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

from web.main import app


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.elements: list[tuple[str, dict[str, str | None]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.elements.append((tag, dict(attrs)))

    def handle_endtag(self, tag: str) -> None:
        self.elements.append((f"/{tag}", {}))


class PageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = app.test_client()
        assert app.static_folder is not None
        cls.static = Path(app.static_folder)
        with patch("web.main._RELEASES", cls.static / "not-published.json"):
            cls.response = cls.client.get("/")
        cls.page = PageParser()
        cls.page.feed(cls.response.get_data(as_text=True))

    def test_home_has_a_single_heading_and_main_landmark(self) -> None:
        self.assertEqual(self.response.status_code, 200)
        self.assertEqual(sum(tag == "h1" for tag, _ in self.page.elements), 1)
        main = [attrs for tag, attrs in self.page.elements if tag == "main"]
        self.assertEqual(len(main), 1)
        self.assertEqual(main[0]["id"], "main")
        self.assertIn(
            ("a", {"class": "skip-link", "href": "#main"}), self.page.elements
        )

    def test_title_identifies_the_collection(self) -> None:
        expected = "ImageWalker Collection | Windows Photo Software"
        found = re.search(
            r"<title>(.*?)</title>", self.response.get_data(as_text=True), re.S
        )
        assert found is not None
        self.assertEqual(unescape(found.group(1)), expected)
        for name in ("og:title", "twitter:title"):
            with self.subTest(meta=name):
                titles = [
                    attrs.get("content")
                    for tag, attrs in self.page.elements
                    if tag == "meta"
                    and (attrs.get("property") or attrs.get("name")) == name
                ]
                self.assertEqual(titles, [expected])

    def test_about_and_versions_are_inside_main(self) -> None:
        elements = self.page.elements
        end_main = elements.index(("/main", {}))
        about = next(
            index for index, (_, attrs) in enumerate(elements)
            if attrs.get("id") == "about"
        )
        end_about = elements.index(("/section", {}), about)
        self.assertLess(end_about, end_main)
        version_rows = [
            index for index, (_, attrs) in enumerate(elements)
            if attrs.get("class") == "version-row"
        ]
        self.assertEqual(len(version_rows), 5)
        self.assertTrue(all(about < index < end_about for index in version_rows))
        self.assertIn("downloaded more than two million times", self.response.get_data(as_text=True))
        for path in ("/about", "/about.html"):
            with self.subTest(path=path), self.client.get(path) as response:
                self.assertEqual(response.status_code, 301)
                self.assertEqual(response.headers["Location"], "/#about")

    def test_images_reserve_their_actual_aspect_ratios(self) -> None:
        images = [
            attrs for tag, attrs in self.page.elements
            if tag == "img" and str(attrs.get("src")).endswith(".png")
        ]
        self.assertEqual(len(images), 7)
        for image in images:
            with self.subTest(src=image["src"]):
                self.assertTrue(image.get("alt"))
                source = self.static / str(image["src"]).removeprefix("/static/")
                width, height = struct.unpack(">II", source.read_bytes()[16:24])
                self.assertEqual(int(image.get("width") or 0), width)
                self.assertEqual(int(image.get("height") or 0), height)

    def test_screenshot_links_open_larger_images_without_download_attributes(self) -> None:
        links = [
            attrs for tag, attrs in self.page.elements
            if tag == "a" and str(attrs.get("href")).startswith("/static/screenshots/")
        ]
        self.assertEqual(
            [attrs["href"] for attrs in links],
            [f"/static/screenshots/imagewalker-{version}.png" for version in ("3.0", "2.3", "2.2", "2.0", "1.0")],
        )
        self.assertTrue(all("download" not in attrs for attrs in links))

    def test_version_rows_show_release_years_and_theme_songs(self) -> None:
        years = [attrs["datetime"] for tag, attrs in self.page.elements if tag == "time"]
        songs = [
            str(attrs.get("href")).split("v=", 1)[1]
            for tag, attrs in self.page.elements
            if tag == "a" and str(attrs.get("href")).startswith("https://www.youtube.com/watch?v=")
        ]
        self.assertEqual(years, ["2026", "2006", "2003", "2001", "1998"])
        self.assertEqual(songs, ["u2ah9tWTkmk", "-N4jf6rtyuw", "WpYeekQkAdc", "75fyFAh29XY", "TLGWQfK-6DY"])

    def test_my_sites_has_five_cards_and_diffractor_has_only_the_banner(self) -> None:
        links = [attrs for tag, attrs in self.page.elements if tag == "a"]
        cards = [attrs["href"] for attrs in links if attrs.get("class") == "site-card-link"]
        self.assertEqual(cards, [
            "https://zacwalk.com/",
            "https://64ready.com/",
            "https://alphagalactica.com/",
            "https://oldthinkpad.com/",
            "https://rethinkify.com/",
        ])
        self.assertEqual(
            [attrs.get("id") for attrs in links if attrs.get("href") == "https://diffractor.com/"],
            ["biglink"],
        )

    def test_header_image_can_shrink_to_a_phone_width(self) -> None:
        stylesheet = (self.static / "iw.css").read_text(encoding="utf-8")
        rule = re.search(r"\.header img\s*\{([^}]+)}", stylesheet)
        assert rule is not None
        self.assertIn("max-width: 100%", rule.group(1))

    def test_cta_hover_sets_the_links_own_foreground(self) -> None:
        stylesheet = (self.static / "iw.css").read_text(encoding="utf-8")
        rule = re.search(r"#biglink:hover\s*\{([^}]+)}", stylesheet)
        assert rule is not None
        self.assertIn("color: var(--text-primary)", rule.group(1))

    def test_favicon_is_a_served_image(self) -> None:
        icon = next(
            attrs["href"]
            for tag, attrs in self.page.elements
            if tag == "link" and attrs.get("rel") == "icon"
        )
        for path in (icon, "/favicon.ico"):
            with self.subTest(path=path):
                with self.client.get(path) as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.mimetype, "image/svg+xml")
                    root = ElementTree.fromstring(response.get_data())
                    self.assertTrue(root.tag.endswith("}svg"))

    def test_stylesheet_url_has_a_content_fingerprint(self) -> None:
        stylesheet = next(
            attrs["href"]
            for tag, attrs in self.page.elements
            if tag == "link" and attrs.get("rel") == "stylesheet"
        )
        expected = hashlib.sha256((self.static / "iw.css").read_bytes()).hexdigest()[
            :12
        ]
        self.assertEqual(parse_qs(urlsplit(stylesheet).query).get("v"), [expected])

    def test_retired_downloads_and_screenshots_are_not_served(self) -> None:
        self.assertFalse(any(tag == "a" and "download" in attrs for tag, attrs in self.page.elements))
        for version in ("231", "220", "201"):
            for prefix in ("/", "/static/"):
                with self.client.head(f"{prefix}ImageWalkerSetup{version}.exe") as response:
                    self.assertEqual(response.status_code, 404)
        for name in ("v231.png", "v221.png", "v201.png"):
            with self.client.head(f"/static/{name}") as response:
                self.assertEqual(response.status_code, 404)

    def test_downloads_offer_both_products_through_stable_links(self) -> None:
        releases = {
            "3.0": {"version": "3.0.0.9", "tag": "v3.0.0.9", "files": {
                "imagewalker-3.0-setup.exe": {"bytes": 12_340_000, "sha256": "0" * 64},
                "imagewalker-3.0-portable.zip": {"bytes": 15_000_000, "sha256": "1" * 64},
                "imagewalker_3.0.0.9_amd64.deb": {"bytes": 16_000_000, "sha256": "4" * 64},
            }},
            "legacy": {"version": "2026.12", "tag": "legacy-2026.12", "files": {
                "imagewalker-legacy-setup.exe": {"bytes": 6_000_000, "sha256": "2" * 64},
                "imagewalker-legacy-portable.zip": {"bytes": 17_450_000, "sha256": "3" * 64},
            }},
        }
        with TemporaryDirectory() as folder:
            manifest = Path(folder) / "releases.json"
            manifest.write_text(json.dumps(releases), encoding="utf-8")
            with patch("web.main._RELEASES", manifest):
                response = self.client.get("/")
                redirect = self.client.get("/download/imagewalker-legacy-setup.exe")
                deb = self.client.get("/download/imagewalker_3.0.0.9_amd64.deb")
                retired = self.client.get("/download/imagewalker-setup.exe")
        self.assertEqual(response.status_code, 200)
        page = PageParser()
        page.feed(response.get_data(as_text=True))
        self.assertIn(("a", {"href": "#downloads"}), page.elements)
        links = [attrs["href"] for tag, attrs in page.elements if tag == "a" and "download" in attrs]
        self.assertEqual(links, [
            "/download/imagewalker-3.0-setup.exe",
            "/download/imagewalker-3.0-portable.zip",
            "/download/imagewalker_3.0.0.9_amd64.deb",
            "/download/imagewalker-legacy-setup.exe",
            "/download/imagewalker-legacy-portable.zip",
        ])
        text = response.get_data(as_text=True)
        self.assertIn("Version 3.0.0.9", text)
        self.assertIn("(.exe, 12.3&nbsp;MB)", text)
        self.assertIn("Debian amd64 (.deb, 16.0&nbsp;MB)", text)
        rows = [attrs["href"] for tag, attrs in page.elements
                if tag == "a" and str(attrs.get("href")).startswith("#download-")]
        self.assertEqual(rows, ["#download-3-0"] + ["#download-legacy"] * 4)
        self.assertEqual(redirect.status_code, 302)
        self.assertEqual(
            redirect.headers["Location"],
            "https://github.com/ZacWalk/imagewalker/releases/download/legacy-2026.12/imagewalker-legacy-setup.exe",
        )
        self.assertEqual(retired.status_code, 404)
        self.assertEqual(deb.status_code, 302)
        self.assertEqual(
            deb.headers["Location"],
            "https://github.com/ZacWalk/imagewalker/releases/download/v3.0.0.9/imagewalker_3.0.0.9_amd64.deb",
        )

    def test_collection_links_lead_to_the_downloads(self) -> None:
        for path in (
            "/static/collection/3.0.0.7/imagewalker-setup.exe",
            "/static/collection/3.0.0.4/imagewalker-portable.zip",
        ):
            with self.subTest(path=path), self.client.get(path) as response:
                self.assertEqual(response.status_code, 301)
                self.assertEqual(response.headers["Location"], "/#downloads")
        handlers = re.findall(r"^- url: (\S+)", (Path(app.root_path) / "app.yaml").read_text(encoding="utf-8"), re.M)
        self.assertLess(handlers.index("/static/collection/.*"), handlers.index("/static"))

    def test_published_releases_describe_both_products(self) -> None:
        releases = json.loads((Path(app.root_path) / "releases.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(releases), ["3.0", "legacy"])
        for key, release in releases.items():
            with self.subTest(product=key):
                self.assertEqual(release["product"], key)
                self.assertTrue(release["signed"])
                self.assertTrue(release["tag"].startswith("v3." if key == "3.0" else "legacy-"))
                extensions = ["deb", "exe", "zip"] if key == "3.0" else ["exe", "zip"]
                self.assertEqual(sorted(name.rsplit(".", 1)[1] for name in release["files"]), extensions)
                for details in release["files"].values():
                    self.assertGreater(details["bytes"], 0)
                    self.assertRegex(details["sha256"], r"^[0-9a-f]{64}$")

    def test_support_points_to_github_issues(self) -> None:
        self.assertIn(
            ("a", {"href": "https://github.com/ZacWalk/imagewalker/issues"}),
            self.page.elements,
        )

    def test_canonical_redirects_preserve_paths_and_queries(self) -> None:
        response = self.client.get(
            "/?source=archive", base_url="https://www.imagewalker.com"
        )
        self.assertEqual(response.status_code, 301)
        self.assertEqual(
            response.headers["Location"], "https://imagewalker.com/?source=archive"
        )
        self.assertEqual(self.client.get("/missing-page").status_code, 404)

    def test_robots_and_sitemap_use_the_canonical_origin(self) -> None:
        robots = self.client.get("/robots.txt")
        self.assertEqual(robots.status_code, 200)
        self.assertIn(
            "Sitemap: https://imagewalker.com/sitemap.xml",
            robots.get_data(as_text=True),
        )
        sitemap = self.client.get("/sitemap.xml")
        self.assertEqual(sitemap.status_code, 200)
        root = ElementTree.fromstring(sitemap.get_data())
        self.assertEqual(
            [node.text for node in root.iter() if node.tag.endswith("}loc")],
            ["https://imagewalker.com/"],
        )
        robots.close()
        sitemap.close()

    def test_structured_data_declares_free_software_application(self) -> None:
        match = re.search(
            r'<script type="application/ld\+json">\s*(.*?)\s*</script>',
            self.response.get_data(as_text=True),
            re.S,
        )
        assert match is not None
        app_ld = json.loads(match.group(1))
        self.assertEqual(app_ld["@type"], "SoftwareApplication")
        self.assertEqual(
            app_ld["offers"],
            {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
        )

    def test_health_and_security_headers(self) -> None:
        health = self.client.get("/health", base_url="https://www.imagewalker.com")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.get_data(as_text=True), "ok")
        csp = self.response.headers.get("Content-Security-Policy", "")
        self.assertIn("default-src 'none'", csp)
        self.assertIn("script-src 'self'", csp)
        robots = self.client.get("/robots.txt")
        self.assertIn("Disallow: /health", robots.get_data(as_text=True))
        robots.close()

    def test_missing_page_and_static_subdirectory_return_custom_404(self) -> None:
        for path in ("/missing-page", "/screenshots"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 404)
                body = response.get_data(as_text=True)
                self.assertIn("Page not found", body)
                self.assertIn('name="robots" content="noindex, follow"', body)

    def test_partial_release_manifest_does_not_error(self) -> None:
        partial = {
            "3.0": {
                "version": "3.0.0.9",
                "tag": "v3.0.0.9",
                "files": {
                    "imagewalker-3.0-setup.exe": {"bytes": 12_000_000, "sha256": "0" * 64}
                },
            }
        }
        with TemporaryDirectory() as folder:
            manifest = Path(folder) / "releases.json"
            manifest.write_text(json.dumps(partial), encoding="utf-8")
            with patch("web.main._RELEASES", manifest):
                response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("/download/imagewalker-3.0-setup.exe", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
