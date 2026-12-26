"""Offline checks for opt-in, exact YouTube downloads and local playback."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from video_download import VideoCatalog
from video_relay import SavedVideo, VideoRelay
from video_resolver import ResolveError
from video_youtube import MAX_BYTES, YouTubeDownloads, _download, _matches, _retrieve
from workspace_server import WorkspaceServer

IDENT = "wMnOo2zcjXA"
URL = "https://www.youtube.com/watch?v=" + IDENT
POST = {"platform": "youtube", "page_url": URL, "title": "First flight on Mars",
        "id": IDENT, "metadata_available": True, "status": "guest_check", "sources": []}
TOOLS = all(shutil.which(tool) for tool in ("node", "ffmpeg", "ffprobe"))


def offer(service):
    info = dict(POST)
    service.attach(info)
    return {"provider": "yoink", "offer": info["provider"]["offer"], "quality": 480}


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.folder = Path(self.root.name)
        self.catalog = VideoCatalog(self.folder)
        self.downloads = YouTubeDownloads(VideoRelay())

    @patch("video_youtube._retrieve")
    def test_requires_a_resolved_public_post_and_explicit_quality(self, retrieve):
        for fields in ({"id": "invalid"}, {"id": None}, {"title": ""}, {"platform": "tiktok"},
                       {"metadata_available": False}, {"sources": [{"kind": "video"}]},
                       *({"status": x} for x in ["missing", "denied", "restricted", "login", "verify"])):
            info = {**POST, **fields}
            self.downloads.attach(info)
            self.assertNotIn("provider", info)
        request = offer(self.downloads)
        self.assertRegex(request["offer"], r"^[A-Za-z0-9_-]{32}$")
        for params in (None, [], {}, {"url": URL}, {**request, "provider": "other"},
                       {**request, "offer": []}, {**request, "url": URL}, {**request, "path": "/tmp/example"},
                       *({**request, "quality": x} for x in [0, "480", False, 480.0, 360, 2160])):
            with self.assertRaisesRegex(ResolveError, "invalid"):
                self.downloads.download(params, self.catalog, self.fail)
        with self.assertRaisesRegex(ResolveError, "expired"):
            self.downloads.download({**request, "offer": "wrong"}, self.catalog, self.fail)
        with patch("video_youtube.time.monotonic", return_value=1e16):
            with self.assertRaisesRegex(ResolveError, "expired"):
                self.downloads.download(request, self.catalog, self.fail)
            self.downloads.expire()
        self.assertFalse(self.downloads.offers)
        retrieve.assert_not_called()

    @patch("video_youtube._download")
    def test_concurrent_request_is_rejected_and_cancel_frees_slot(self, download):
        request = offer(self.downloads)
        def cancelling(*args):
            with self.assertRaisesRegex(ResolveError, "busy"):
                self.downloads.download(request, self.catalog, self.fail)
            raise BrokenPipeError
        download.side_effect = cancelling
        with self.assertRaises(BrokenPipeError):
            self.downloads.download(request, self.catalog, self.fail)
        self.assertFalse(self.downloads.running)
        self.assertTrue(self.catalog.slots.acquire(blocking=False))
        self.assertTrue(self.catalog.slots.acquire(blocking=False))
        self.assertFalse(self.catalog.slots.acquire(blocking=False))

    def test_identity_and_file_names(self):
        self.assertTrue(_matches("First flight - on Mars (480p).mp4", POST["title"], IDENT))
        self.assertTrue(_matches("cafe_直升机.mp4", "Café 直升机", IDENT))
        self.assertTrue(_matches(f"movie [{IDENT}].mp4", POST["title"], IDENT))
        for name in [None, "unrelated.mp4", IDENT + ".app", "../" + IDENT + ".mp4",
                     IDENT + ".mp4.exe", IDENT + "\n.mp4"]:
            self.assertFalse(_matches(name, POST["title"], IDENT))

    @patch("video_youtube.subprocess.Popen")
    def test_browser_errors_are_sanitized_and_do_not_echo_urls(self, popen):
        child = popen.return_value
        child.returncode = 0
        for raw, reason in [(b"oops", "browser"), (b'{"ok":true,"host":"elsewhere"}', "provider"),
                            (b'{"error":"https://example.invalid/private"}', "provider"),
                            (b'{"error":"oversize"}', "provider_limit"), (b'{"error":"guest_check"}', "guest_check")]:
            child.communicate.return_value = raw, None
            with self.assertRaisesRegex(ResolveError, "^" + reason + "$"):
                _retrieve(self.folder, IDENT, 480, self.fail)
        self.assertEqual(popen.call_args.args[0][-2:], [IDENT, "480"])

    @patch("video_youtube.subprocess.Popen")
    def test_cancellation_stops_browser_and_clamps_progress(self, popen):
        child = popen.return_value
        child.poll.return_value = None
        child.communicate.side_effect = [subprocess.TimeoutExpired("node", 1), (b"", None)]
        (self.folder / "status").write_text("receiving 379")
        def cancel(data):
            self.assertEqual((data["stage"], data["percent"]), ("receiving", 100))
            raise BrokenPipeError
        with self.assertRaises(BrokenPipeError):
            _retrieve(self.folder, IDENT, 480, cancel)
        child.terminate.assert_called_once()

    @patch("video_youtube.shutil.which", return_value="/test/tool")
    @patch("video_youtube._retrieve")
    def test_bad_format_or_oversize_never_published(self, retrieve, _):
        def simulated(directory, *args):
            with (directory / "source").open("wb") as fp:
                fp.write(b"<html>not a movie</html>")
            return POST["title"] + ".mp4"
        retrieve.side_effect = simulated
        for limit, expected in [(10, "provider_limit"), (MAX_BYTES, "not_media")]:
            with patch("video_youtube.MAX_BYTES", limit), self.assertRaisesRegex(ResolveError, expected):
                _download(self.folder, IDENT, POST["title"], 480, lambda event: None)
            self.assertEqual(list(self.folder.iterdir()), [])

    def test_local_file_replaced_deleted_or_symlinked(self):
        original = self.folder / "first.mp4"
        original.write_bytes(b"verified")
        media = SavedVideo.capture(original)
        with media.open() as stream:
            self.assertEqual(stream.read(), b"verified")
        other = self.folder / "second.mp4"
        original.rename(other)
        with self.assertRaisesRegex(ResolveError, "expired"):
            media.open()
        if hasattr(os, "symlink"):
            original.symlink_to(other)
            with self.assertRaisesRegex(ResolveError, "expired"):
                media.open()
            original.unlink()
        original.write_bytes(b"replaced")
        with self.assertRaisesRegex(ResolveError, "expired"):
            media.open()


@unittest.skipUnless(TOOLS, "requires Node, FFmpeg and ffprobe")
class ProviderServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.root.name)
        cls.clip = cls.folder / "sample.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=size=854x480:rate=5",
                        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "1", "-threads", "2",
                        "-c:v", "mpeg4", "-c:a", "aac", str(cls.clip)], check=True)
        cls.server = WorkspaceServer(("127.0.0.1", 0), None, Path("unused.html"))
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        cls.auth = {"Origin": cls.base, "X-Workspace-Token": cls.server.edit_token, "Content-Type": "application/json"}
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.root.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=self.folder)
        self.addCleanup(self.temp.cleanup)
        self.saved = Path(self.temp.name)
        self.server.video_folders.folder = self.saved
        self.server.video_folders.key = "test-choice"
        self.server.youtube_downloads = YouTubeDownloads(self.server.video_relay)
        resolver = patch("workspace_server.resolve_video", side_effect=lambda _: dict(POST))
        resolver.start()
        self.addCleanup(resolver.stop)
        provider = patch("video_youtube._retrieve", side_effect=self.retrieve)
        self.received = provider.start()
        self.addCleanup(provider.stop)

    def retrieve(self, directory, ident, quality, emit):
        self.assertEqual(ident, IDENT)
        shutil.copyfile(self.clip, directory / "source")
        return POST["title"] + ".mp4"

    def request(self, path, status=200, headers=None, method="GET", data=None):
        req = Request(self.base + path, method=method, headers=headers or {}, data=data)
        try:
            res = urlopen(req, timeout=12)
        except HTTPError as exc:
            res = exc
        with res:
            self.assertEqual(res.code, status)
            return res.headers, res.read()

    def post(self, action, data, status=200, **overrides):
        if action == "download":
            data = {"folder_id": "test-choice", **data}
        _, body = self.request("/api/video/" + action, status, {**self.auth, **overrides}, "POST",
                               json.dumps(data).encode())
        return [json.loads(line) for line in body.splitlines()]

    def resolve(self):
        return self.post("resolve", {"url": URL})[0]["provider"]

    def test_gated_save_full_bytes_range_seek_reuse_and_revocation(self):
        provider = self.resolve()
        self.assertEqual(provider["saved"], [])
        params = {"provider": "yoink", "offer": provider["offer"], "quality": 480}
        self.post("download", params, 403, Origin="https://elsewhere.invalid")
        self.post("download", params, 403, **{"X-Workspace-Token": "bad"})
        self.received.assert_not_called()
        records = self.post("download", params)
        self.assertEqual([row["stage"] for row in records], ["starting", "provider", "verify", "publishing", "saved"])
        info = records[-1]
        self.assertEqual((info["width"], info["height"], info["quality"], info["audio"]), (854, 480, 480, "aac"))
        self.assertEqual(Path(info["path"]).parent, self.saved)
        path = info["local"]
        self.assertRegex(path, r"^/api/video/stream/[a-zA-Z0-9_-]{32}$")
        binary = self.clip.read_bytes()
        headers, body = self.request(path, method="HEAD")
        self.assertEqual((headers["Content-Type"], int(headers["Content-Length"]), body), ("video/mp4", len(binary), b""))
        self.assertEqual(self.request(path, headers={"Sec-Fetch-Site": "none"})[1], binary)
        for value, payload in [("0-31", binary[:32]), ("6-", binary[6:]), ("-16", binary[-16:]),
                               ("7-9999999", binary[7:])]:
            headers, body = self.request(path, 206, {"Range": "bytes=" + value})
            self.assertEqual((headers["Accept-Ranges"], int(headers["Content-Length"]), body),
                             ("bytes", len(payload), payload))
        headers, _ = self.request(path, 416, {"Range": f"bytes={len(binary)}-"})
        self.assertEqual(headers["Content-Range"], f"bytes */{len(binary)}")
        self.request(path, 416, {"Range": "bytes=0-3,8-11"})
        self.request(path, 403, {"Sec-Fetch-Site": "cross-site"})
        self.request(path, 403, {"Origin": "https://elsewhere.invalid"})
        cached = self.resolve()["saved"][0]
        self.assertNotEqual(cached["local"], path)
        self.assertEqual(self.post("download", params)[-1]["path"], info["path"])
        self.received.assert_called_once()
        self.assertEqual(len(list(self.saved.iterdir())), 1)
        # A valid handle is bound to the original file, including size and mtime.
        Path(info["path"]).write_bytes(b"replaced")
        self.request(path, 410)
        self.assertEqual(self.resolve()["saved"], [])

    def test_provider_downgrade_and_decode_failure_leave_no_file(self):
        params = {"provider": "yoink", "offer": self.resolve()["offer"], "quality": 720}
        records = self.post("download", params)
        self.assertEqual(records[-1], {"stage": "error", "error": "resolution_mismatch", "requested": 720, "actual": 480})
        with patch("video_youtube._run", side_effect=ResolveError("invalid_file")):
            error = self.post("download", {**params, "quality": 480})[-1]
        self.assertEqual(error, {"stage": "error", "error": "invalid_file"})
        self.assertEqual(self.resolve()["saved"], [])
        self.assertEqual(list(self.saved.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
