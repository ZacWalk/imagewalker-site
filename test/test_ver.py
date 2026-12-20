import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs

import web.main as iw_main
from web.main import app


class VersionCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = app.test_client()

    def _manifest_file(self, folder: str, version: str = "3.0.0.9") -> Path:
        releases = {
            "3.0": {
                "version": version,
                "tag": f"v{version}",
                "files": {
                    "imagewalker-3.0-setup.exe": {
                        "bytes": 12_500_000,
                        "sha256": "0" * 64,
                    },
                    "imagewalker-3.0-portable.zip": {
                        "bytes": 16_300_000,
                        "sha256": "1" * 64,
                    },
                },
            }
        }
        manifest = Path(folder) / "releases.json"
        manifest.write_text(json.dumps(releases), encoding="utf-8")
        return manifest

    def test_ver_prompts_older_version_and_never_downgrades(self) -> None:
        with TemporaryDirectory() as folder:
            manifest = self._manifest_file(folder, "3.0.0.9")
            with (
                patch("web.main._RELEASES", manifest),
                patch("web.main._schedule_diffractor_report") as schedule,
            ):
                older = self.client.get("/ver?v=3.0.0.8&f=1&os=Windows+11&s=104811")
                current = self.client.get("/ver?v=3.0.0.9")
                newer = self.client.get("/ver?v=3.0.0.10")
                missing = self.client.get("/ver")
                malformed = self.client.get("/ver?v=not-a-version&os=" + "x" * 200)

        self.assertEqual(older.status_code, 200)
        self.assertEqual(older.headers.get("Cache-Control"), "no-store")
        self.assertEqual(older.headers.get("X-Robots-Tag"), "noindex, nofollow")
        self.assertEqual(
            older.get_json(), {"current_version": "3.0.0.9", "action": "update"}
        )
        self.assertEqual(
            current.get_json(), {"current_version": "3.0.0.9", "action": "none"}
        )
        self.assertEqual(
            newer.get_json(), {"current_version": "3.0.0.9", "action": "none"}
        )
        self.assertEqual(
            missing.get_json(), {"current_version": "3.0.0.9", "action": "none"}
        )
        self.assertEqual(
            malformed.get_json(), {"current_version": "3.0.0.9", "action": "none"}
        )

        # Only valid versions trigger async forwarding, with validated fields.
        self.assertEqual(schedule.call_count, 3)
        self.assertEqual(
            schedule.call_args_list[0].args[0],
            {"v": "3.0.0.8", "f": "1", "os": "Windows 11", "s": "104811"},
        )
        self.assertEqual(schedule.call_args_list[1].args[0], {"v": "3.0.0.9"})
        self.assertEqual(schedule.call_args_list[2].args[0], {"v": "3.0.0.10"})

    def test_ver_drops_unvalidated_forward_fields(self) -> None:
        with TemporaryDirectory() as folder:
            manifest = self._manifest_file(folder, "3.0.0.9")
            with (
                patch("web.main._RELEASES", manifest),
                patch("web.main._schedule_diffractor_report") as schedule,
            ):
                resp = self.client.get(
                    "/ver?v=3.0.0.8&f=yes&os=<script>&s=not-hex"
                )
        self.assertEqual(resp.status_code, 200)
        schedule.assert_called_once_with({"v": "3.0.0.8"})

    def test_schedule_diffractor_report_posts_asynchronously(self) -> None:
        captured: dict[str, object] = {}
        done = threading.Event()

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _n=-1):
                return b'{"ok": true}'

        def fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            captured["method"] = req.get_method()
            captured["timeout"] = timeout
            captured["body"] = parse_qs(req.data.decode("utf-8"))
            done.set()
            return FakeResponse()

        with (
            patch.object(iw_main, "_IS_PROD", True),
            patch("web.main.urlopen", side_effect=fake_urlopen),
        ):
            future = iw_main._schedule_diffractor_report(
                {"v": "3.0.0.8", "f": "1", "os": "Windows 11", "s": "abc"}
            )
            self.assertIsNotNone(future)
            assert future is not None
            future.result(timeout=5)

        self.assertTrue(done.is_set())
        self.assertEqual(captured["url"], "https://diffractor.com/ver/imagewalker")
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(
            captured["body"],
            {"v": ["3.0.0.8"], "f": ["1"], "os": ["Windows 11"], "s": ["abc"]},
        )

    def test_schedule_diffractor_report_skips_in_local_mode(self) -> None:
        with (
            patch.object(iw_main, "_IS_PROD", False),
            patch.dict("os.environ", {}, clear=False),
            patch("web.main._send_diffractor_report") as send,
        ):
            self.assertIsNone(iw_main._schedule_diffractor_report({"v": "3.0.0.8"}))
            send.assert_not_called()

    def test_ver_never_fails_when_diffractor_report_errors_or_times_out(self) -> None:
        class SlowFuture:
            def result(self, timeout=None):
                raise TimeoutError("timed out")

        with TemporaryDirectory() as folder:
            manifest = self._manifest_file(folder, "3.0.0.9")
            with (
                patch("web.main._RELEASES", manifest),
                patch(
                    "web.main._schedule_diffractor_report",
                    return_value=SlowFuture(),
                ),
            ):
                resp = self.client.get("/ver?v=3.0.0.8")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp.get_json(), {"current_version": "3.0.0.9", "action": "update"}
        )

    def test_root_setup_redirect_matches_30_release(self) -> None:
        with TemporaryDirectory() as folder:
            manifest = self._manifest_file(folder, "3.0.0.9")
            with patch("web.main._RELEASES", manifest):
                resp = self.client.get("/imagewalker-3.0-setup.exe")
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.headers.get("Cache-Control"), "no-cache")
        self.assertEqual(resp.headers.get("X-Robots-Tag"), "noindex, nofollow")
        self.assertEqual(
            resp.headers["Location"],
            "https://github.com/ZacWalk/imagewalker/releases/download/v3.0.0.9/imagewalker-3.0-setup.exe",
        )

    def test_root_setups_redirect_to_each_build_the_updater_asks_for(self) -> None:
        # ImageWalker 3.0 fetches the setup for the Windows it runs on: the 32-bit
        # build's ends in -x86.
        releases = {"3.0": {"version": "3.0.0.10", "tag": "v3.0.0.10", "files": {
            "imagewalker-3.0-setup.exe": {"bytes": 11_000_000, "sha256": "0" * 64},
            "imagewalker-3.0-setup-x86.exe": {"bytes": 9_000_000, "sha256": "1" * 64},
        }}}
        with TemporaryDirectory() as folder:
            manifest = Path(folder) / "releases.json"
            manifest.write_text(json.dumps(releases), encoding="utf-8")
            with patch("web.main._RELEASES", manifest):
                responses = {
                    name: self.client.get(f"/{name}")
                    for name in ("imagewalker-3.0-setup.exe", "imagewalker-3.0-setup-x86.exe")
                }
        for name, resp in responses.items():
            with self.subTest(name=name):
                self.assertEqual(resp.status_code, 302)
                self.assertEqual(
                    resp.headers["Location"],
                    f"https://github.com/ZacWalk/imagewalker/releases/download/v3.0.0.10/{name}",
                )


if __name__ == "__main__":
    unittest.main()
