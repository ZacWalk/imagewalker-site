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


def _image_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if path.suffix == ".png":
        return struct.unpack(">II", data[16:24])
    if path.suffix == ".webp":
        assert data[:4] == b"RIFF" and data[8:12] == b"WEBP"
        chunk = data[12:16]
        if chunk == b"VP8 ":
            width = struct.unpack("<H", data[26:28])[0] & 0x3FFF
            height = struct.unpack("<H", data[28:30])[0] & 0x3FFF
            return width, height
        if chunk == b"VP8L":
            bits = struct.unpack("<I", data[21:25])[0]
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        if chunk == b"VP8X":
            width = 1 + int.from_bytes(data[24:27], "little")
            height = 1 + int.from_bytes(data[27:30], "little")
            return width, height
    raise AssertionError(f"Unsupported image format: {path}")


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
        html = self.response.get_data(as_text=True)
        self.assertTrue(html.startswith("<!DOCTYPE html>"))
        headings = [attrs for tag, attrs in self.page.elements if tag == "h1"]
        self.assertEqual(len(headings), 1)
        self.assertEqual(headings[0].get("id"), "hero-heading")
        self.assertIn(
            '<h1 id="hero-heading">A minimal photo and video browser</h1>', html
        )
        main = [attrs for tag, attrs in self.page.elements if tag == "main"]
        self.assertEqual(len(main), 1)
        self.assertEqual(main[0]["id"], "main")
        self.assertIn(
            ("a", {"class": "skip-link", "href": "#main"}), self.page.elements
        )

    def test_title_names_the_minimal_browser(self) -> None:
        expected = "ImageWalker | Minimal Photo and Video Browser for Windows & Linux"
        html = self.response.get_data(as_text=True)
        found = re.search(r"<title>(.*?)</title>", html, re.S)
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
        metas = {
            (attrs.get("property") or attrs.get("name")): attrs.get("content") or ""
            for tag, attrs in self.page.elements
            if tag == "meta" and (attrs.get("property") or attrs.get("name"))
        }
        self.assertLessEqual(len(metas["description"]), 155)
        self.assertEqual(metas.get("og:image:width"), "1280")
        self.assertEqual(metas.get("og:image:height"), "800")
        self.assertEqual(metas.get("og:image:type"), "image/png")
        self.assertTrue(metas.get("twitter:image:alt"))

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
        for path, target in (
            ("/about", "/#about"),
            ("/about/", "/#about"),
            ("/about.html", "/#about"),
            ("/legal/", "/legal"),
            ("/index.html", "/"),
            ("/download.html", "/#downloads"),
            ("/title.png", "/static/title.png"),
        ):
            with self.subTest(path=path), self.client.get(path) as response:
                self.assertEqual(response.status_code, 301)
                self.assertEqual(response.headers["Location"], target)

    def test_images_reserve_their_actual_aspect_ratios(self) -> None:
        images = [
            attrs
            for tag, attrs in self.page.elements
            if tag == "img"
            and (
                urlsplit(str(attrs.get("src"))).path.endswith(".png")
                or (
                    urlsplit(str(attrs.get("src"))).path.startswith(
                        "/static/screenshots/"
                    )
                    and urlsplit(str(attrs.get("src"))).path.endswith(".webp")
                )
            )
        ]
        self.assertEqual(len(images), 8)
        for image in images:
            src = str(image["src"])
            path = urlsplit(src).path
            with self.subTest(src=src):
                self.assertTrue(parse_qs(urlsplit(src).query).get("v"))
                # Diffractor's lamp sits beside its name in the comparison, so it is decorative.
                if path == "/static/bulb.png":
                    self.assertEqual(image.get("alt"), "")
                    self.assertEqual(image.get("loading"), "lazy")
                    self.assertEqual(image.get("decoding"), "async")
                else:
                    self.assertTrue(image.get("alt"))
                if path == "/static/screenshots/imagewalker-3.0.png":
                    self.assertEqual(image.get("fetchpriority"), "high")
                    self.assertNotIn("decoding", image)
                source = self.static / path.removeprefix("/static/")
                width, height = _image_dimensions(source)
                self.assertEqual(int(image.get("width") or 0), width)
                self.assertEqual(int(image.get("height") or 0), height)
        favicon_img = next(
            attrs
            for tag, attrs in self.page.elements
            if tag == "img"
            and urlsplit(str(attrs.get("src"))).path == "/static/favicon.svg"
        )
        self.assertEqual(favicon_img.get("loading"), "lazy")
        self.assertEqual(favicon_img.get("decoding"), "async")
        hero_sources = [
            attrs
            for tag, attrs in self.page.elements
            if tag == "source" and attrs.get("type") == "image/webp"
        ]
        self.assertEqual(len(hero_sources), 1)
        srcset = str(hero_sources[0].get("srcset") or "")
        self.assertIn("screenshots/imagewalker-3.0-640.webp", srcset)
        self.assertIn("screenshots/imagewalker-3.0.webp", srcset)

    def test_screenshot_links_open_larger_images_without_download_attributes(self) -> None:
        links = [
            attrs for tag, attrs in self.page.elements
            if tag == "a" and str(attrs.get("href")).startswith("/static/screenshots/")
        ]
        self.assertEqual(
            [urlsplit(str(attrs["href"])).path for attrs in links],
            [f"/static/screenshots/imagewalker-{version}.png" for version in ("3.0", "3.0", "2.3", "2.2", "2.0", "1.0")],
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

    def test_my_sites_replaces_imagewalker_and_diffractor_is_offered_as_the_indexed_choice(self) -> None:
        elements = self.page.elements
        links = [attrs for tag, attrs in elements if tag == "a"]
        cards = [attrs["href"] for attrs in links if attrs.get("class") == "site-card-link"]
        self.assertEqual(cards, [
            "https://diffractor.com/",
            "https://64ready.com/",
            "https://zacwalk.com/",
            "https://alphagalactica.com/",
            "https://oldthinkpad.com/",
            "https://rethinkify.com/",
        ])
        # The hero names Diffractor for whoever came for it, the comparison offers it, and My other sites lists it.
        sections = {attrs["id"]: index for index, (_, attrs) in enumerate(elements) if attrs.get("id")}
        diffractor = [
            index for index, (tag, attrs) in enumerate(elements)
            if tag == "a" and attrs.get("href") == "https://diffractor.com/"
        ]
        self.assertEqual(len(diffractor), 3)
        self.assertLess(sections["downloads"], diffractor[0])
        self.assertLess(diffractor[0], sections["compare"])
        self.assertLess(sections["compare"], diffractor[1])
        self.assertLess(diffractor[1], sections["about"])
        self.assertLess(sections["my-sites"], diffractor[2])
        self.assertIn(("a", {"href": "#compare"}), elements)
        self.assertNotIn("sponsor", self.response.get_data(as_text=True).lower())

    def test_header_image_can_shrink_to_a_phone_width(self) -> None:
        stylesheet = (self.static / "iw.css").read_text(encoding="utf-8")
        rule = re.search(r"\.header img\s*\{([^}]+)}", stylesheet)
        assert rule is not None
        self.assertIn("max-width: 100%", rule.group(1))

    def test_cta_hover_sets_the_links_own_foreground(self) -> None:
        stylesheet = (self.static / "iw.css").read_text(encoding="utf-8")
        rule = re.search(r"\.download-primary:hover, \.choice-action:hover\s*\{([^}]+)}", stylesheet)
        assert rule is not None
        self.assertIn("color: var(--text-primary)", rule.group(1))

    def test_favicon_is_a_served_image(self) -> None:
        svg_icon = next(
            attrs["href"]
            for tag, attrs in self.page.elements
            if tag == "link"
            and attrs.get("rel") == "icon"
            and attrs.get("type") == "image/svg+xml"
        )
        with self.client.get(svg_icon) as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.mimetype, "image/svg+xml")
            root = ElementTree.fromstring(response.get_data())
            self.assertTrue(root.tag.endswith("}svg"))

        ico_icon = next(
            attrs["href"]
            for tag, attrs in self.page.elements
            if tag == "link"
            and attrs.get("rel") == "icon"
            and attrs.get("sizes") == "any"
        )
        with self.client.get("/favicon.ico") as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.mimetype, "image/x-icon")
            self.assertTrue(response.get_data().startswith(b"\x00\x00\x01\x00"))
        with self.client.get(ico_icon) as response:
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.get_data().startswith(b"\x00\x00\x01\x00"))

        png_icons = [
            attrs["href"]
            for tag, attrs in self.page.elements
            if tag == "link"
            and (
                (attrs.get("rel") == "icon" and attrs.get("type") == "image/png")
                or attrs.get("rel") == "apple-touch-icon"
            )
        ]
        self.assertEqual(len(png_icons), 2)
        for path in png_icons:
            with self.subTest(path=path), self.client.get(path) as response:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.mimetype, "image/png")
                self.assertTrue(response.get_data().startswith(b"\x89PNG"))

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
        self.assertIn("for 64-bit Windows 10 and 11", text)
        self.assertNotIn("32- and 64-bit", text)
        self.assertIn("(.exe, 12.3&nbsp;MB)", text)
        self.assertIn("Debian amd64 (.deb, 16.0&nbsp;MB)", text)
        rows = [attrs["href"] for tag, attrs in page.elements
                if tag == "a" and str(attrs.get("href")).startswith("#download-")]
        self.assertEqual(rows, ["#download-3-0"] + ["#download-legacy"] * 4)
        self.assertEqual(redirect.status_code, 302)
        self.assertEqual(redirect.headers.get("Cache-Control"), "no-cache")
        self.assertEqual(redirect.headers.get("X-Robots-Tag"), "noindex, nofollow")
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

    def test_downloads_offer_a_setup_and_zip_for_each_build(self) -> None:
        # Each build of 3.0 has a setup and a ZIP of its own, and the Legacy Collection a ZIP for each beside its one
        # setup: the 32-bit build's end in -x86, after the 64-bit build's.
        releases = {
            "3.0": {"version": "3.0.0.10", "tag": "v3.0.0.10", "files": {
                "imagewalker-3.0-setup.exe": {"bytes": 11_000_000, "sha256": "0" * 64},
                "imagewalker-3.0-setup-x86.exe": {"bytes": 9_000_000, "sha256": "1" * 64},
                "imagewalker-3.0-portable.zip": {"bytes": 16_000_000, "sha256": "2" * 64},
                "imagewalker-3.0-portable-x86.zip": {"bytes": 14_000_000, "sha256": "3" * 64},
                "imagewalker_3.0.0.10_amd64.deb": {"bytes": 24_000_000, "sha256": "4" * 64},
            }},
            "legacy": {"version": "2026.12", "tag": "legacy-2026.12", "files": {
                "imagewalker-legacy-setup.exe": {"bytes": 6_000_000, "sha256": "5" * 64},
                "imagewalker-legacy-portable.zip": {"bytes": 9_000_000, "sha256": "6" * 64},
                "imagewalker-legacy-portable-x86.zip": {"bytes": 8_000_000, "sha256": "7" * 64},
            }},
        }
        with TemporaryDirectory() as folder:
            manifest = Path(folder) / "releases.json"
            manifest.write_text(json.dumps(releases), encoding="utf-8")
            with patch("web.main._RELEASES", manifest):
                response = self.client.get("/")
        page = PageParser()
        page.feed(response.get_data(as_text=True))
        links = [attrs["href"] for tag, attrs in page.elements if tag == "a" and "download" in attrs]
        self.assertEqual(links, [
            "/download/imagewalker-3.0-setup.exe",
            "/download/imagewalker-3.0-portable.zip",
            "/download/imagewalker-3.0-setup-x86.exe",
            "/download/imagewalker-3.0-portable-x86.zip",
            "/download/imagewalker_3.0.0.10_amd64.deb",
            "/download/imagewalker-legacy-setup.exe",
            "/download/imagewalker-legacy-portable.zip",
            "/download/imagewalker-legacy-portable-x86.zip",
        ])
        text = response.get_data(as_text=True)
        self.assertIn("for 32- and 64-bit Windows 10 and 11", text)
        self.assertIn("Download setup (64-bit, .exe, 11.0&nbsp;MB)", text)
        self.assertIn("32-bit setup (.exe, 9.0&nbsp;MB)", text)
        self.assertIn("Portable ZIP (64-bit, 9.0&nbsp;MB)", text)
        self.assertIn("32-bit portable ZIP (8.0&nbsp;MB)", text)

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
                extensions = {name.rsplit(".", 1)[1] for name in release["files"]}
                self.assertLessEqual({"exe", "zip"}, extensions)
                self.assertLessEqual(extensions, {"exe", "zip", "deb"} if key == "3.0" else {"exe", "zip"})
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
        ah = self.client.get("/_ah/warmup", base_url="https://www.imagewalker.com")
        self.assertNotEqual(ah.status_code, 301)

    def test_robots_and_sitemap_use_the_canonical_origin(self) -> None:
        robots = self.client.get("/robots.txt")
        self.assertEqual(robots.status_code, 200)
        robots_text = robots.get_data(as_text=True)
        self.assertIn("Disallow: /download/", robots_text)
        self.assertIn(
            "Sitemap: https://imagewalker.com/sitemap.xml",
            robots_text,
        )
        sitemap = self.client.get("/sitemap.xml")
        self.assertEqual(sitemap.status_code, 200)
        root = ElementTree.fromstring(sitemap.get_data())
        self.assertEqual(
            [node.text for node in root.iter() if node.tag.endswith("}loc")],
            ["https://imagewalker.com/", "https://imagewalker.com/legal"],
        )
        lastmods = [node.text for node in root.iter() if node.tag.endswith("}lastmod")]
        self.assertEqual(len(lastmods), 2)
        for value in lastmods:
            self.assertRegex(value or "", r"^\d{4}-\d{2}-\d{2}$")
        self.assertFalse(
            any(
                node.tag.endswith(("}changefreq", "}priority"))
                for node in root.iter()
            )
        )
        robots.close()
        sitemap.close()

    def test_legal_page_says_what_imagewalker_sends_and_how_to_stop_it(self) -> None:
        self.assertIn(("a", {"href": "/legal"}), self.page.elements)
        response = self.client.get("/legal")
        self.assertEqual(response.status_code, 200)
        self.assertIn("default-src 'none'", response.headers.get("Content-Security-Policy", ""))
        html = response.get_data(as_text=True)
        page = PageParser()
        page.feed(html)
        self.assertEqual(sum(tag == "h1" for tag, _ in page.elements), 1)
        self.assertEqual([attrs.get("id") for tag, attrs in page.elements if tag == "main"], ["main"])
        self.assertIn(("link", {"rel": "canonical", "href": "https://imagewalker.com/legal"}), page.elements)
        found = re.search(r"<title>(.*?)</title>", html, re.S)
        assert found is not None
        self.assertEqual(unescape(found.group(1)), "Legal & Privacy | ImageWalker")
        text = unescape(re.sub(r"\s+", " ", html))
        # The options ImageWalker 3.0 names, so the page tells a user what to turn off.
        for fact in (
            "The Legacy Collection never connects to the internet.",
            "Check for updates by connecting to the internet",
            "Send crash reports to help fix them",
            "a crash is reported automatically by the next start",
            "older than 30 days",
            "help@diffractor.com",
            "Mozilla Public License 2.0",
            "files published before 31 December 2026, were under the MIT License",
        ):
            with self.subTest(fact=fact):
                self.assertIn(fact, text)

    def test_structured_data_declares_the_site_and_a_free_software_application(self) -> None:
        match = re.search(
            r'<script type="application/ld\+json">\s*(.*?)\s*</script>',
            self.response.get_data(as_text=True),
            re.S,
        )
        assert match is not None
        nodes = {node["@type"]: node for node in json.loads(match.group(1))["@graph"]}
        # zacwalk.com's list of sites refers to this WebSite by its @id.
        self.assertEqual(nodes["WebSite"]["@id"], "https://imagewalker.com/#website")
        self.assertEqual(nodes["WebSite"]["about"], {"@id": nodes["SoftwareApplication"]["@id"]})
        self.assertEqual(nodes["WebSite"]["author"], {"@id": "https://zacwalk.com/#zac"})
        app_node = nodes["SoftwareApplication"]
        self.assertEqual(
            app_node["offers"],
            {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
        )
        self.assertTrue(app_node["isAccessibleForFree"])
        self.assertEqual(
            app_node["license"],
            "https://github.com/ZacWalk/imagewalker/blob/master/LICENSE",
        )
        self.assertEqual(
            app_node["screenshot"],
            "https://imagewalker.com/static/screenshots/imagewalker-3.0.png",
        )
        self.assertTrue(str(app_node["downloadUrl"]).startswith("https://"))
        self.assertEqual(nodes["Person"]["@id"], "https://zacwalk.com/#zac")

    def test_health_and_security_headers(self) -> None:
        health = self.client.get("/health", base_url="https://www.imagewalker.com")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.get_data(as_text=True), "ok")
        self.assertEqual(health.headers.get("Cache-Control"), "no-store")
        csp = self.response.headers.get("Content-Security-Policy", "")
        self.assertIn("default-src 'none'", csp)
        self.assertIn("script-src 'self'", csp)
        for path in ("/", "/legal"):
            with self.subTest(path=path):
                resp = self.client.get(path)
                self.assertEqual(
                    resp.headers.get("Cache-Control"),
                    "public, max-age=300, stale-while-revalidate=86400",
                )
                etag = resp.headers.get("ETag")
                self.assertTrue(etag)
                not_modified = self.client.get(path, headers={"If-None-Match": etag})
                self.assertEqual(not_modified.status_code, 304)
        robots = self.client.get("/robots.txt")
        self.assertIn("Disallow: /health", robots.get_data(as_text=True))
        robots.close()

    def test_missing_page_and_static_subdirectory_return_custom_404(self) -> None:
        for path in ("/missing-page", "/screenshots", "/unknown.html", "/foo/bar.html"):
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
