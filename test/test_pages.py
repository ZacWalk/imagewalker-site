import hashlib
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
import re
import struct
import unittest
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

    def test_title_identifies_the_archived_downloads(self) -> None:
        expected = "Archived Windows Photo Software Downloads | ImageWalker"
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

    def test_about_and_archive_are_inside_main(self) -> None:
        elements = self.page.elements
        end_main = elements.index(("/main", {}))
        about = next(
            index for index, (_, attrs) in enumerate(elements)
            if attrs.get("id") == "about"
        )
        self.assertLess(about, end_main)
        version_cards = [
            index for index, (_, attrs) in enumerate(elements)
            if attrs.get("class") == "version-card"
        ]
        self.assertEqual(len(version_cards), 3)
        self.assertTrue(all(index < about for index in version_cards))
        for path in ("/about", "/about.html"):
            with self.subTest(path=path), self.client.get(path) as response:
                self.assertEqual(response.status_code, 301)
                self.assertEqual(response.headers["Location"], "/#about")

    def test_images_reserve_their_actual_aspect_ratios(self) -> None:
        images = [
            attrs for tag, attrs in self.page.elements
            if tag == "img" and str(attrs.get("src")).endswith(".png")
        ]
        self.assertEqual(len(images), 5)
        for image in images:
            with self.subTest(src=image["src"]):
                self.assertTrue(image.get("alt"))
                source = self.static / str(image["src"]).removeprefix("/static/")
                width, height = struct.unpack(">II", source.read_bytes()[16:24])
                self.assertEqual(int(image.get("width") or 0), width)
                self.assertEqual(int(image.get("height") or 0), height)

    def test_my_sites_has_four_cards_and_diffractor_has_only_the_banner(self) -> None:
        links = [attrs for tag, attrs in self.page.elements if tag == "a"]
        cards = [attrs["href"] for attrs in links if attrs.get("class") == "site-card-link"]
        self.assertEqual(cards, [
            "https://zacwalk.com/",
            "https://64ready.com/",
            "https://alphagalactica.com/",
            "https://oldthinkpad.com/",
        ])
        self.assertEqual(
            [attrs.get("id") for attrs in links if attrs.get("href") == "https://www.diffractor.com/"],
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

    def test_archive_downloads_remain_available_without_reading_installers(
        self,
    ) -> None:
        paths = [
            attrs["href"] for tag, attrs in self.page.elements
            if tag == "a" and "download" in attrs
        ]
        self.assertEqual(paths, [
            f"/static/ImageWalkerSetup{version}.exe" for version in ("231", "220", "201")
        ])
        for path in paths:
            with self.subTest(path=path):
                with self.client.head(path) as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertGreater(response.content_length, 0)
                    self.assertEqual(response.get_data(), b"")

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


if __name__ == "__main__":
    unittest.main()
