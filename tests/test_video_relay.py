"""Exercise the real loopback relay with synthetic upstream HTTP responses."""

import io
import json
import threading
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from video_relay import MAX_HANDLES, STREAM_PATH, TTL
from video_resolver import RELAY_SAMPLE, probe_ticket
from workspace_server import WorkspaceServer


class Upstream(io.BytesIO):
    def __init__(self, code=200, payload=b"media", mime="video/mp4", **headers):
        super().__init__(payload)
        self.code = code
        self.headers = Message()
        self.headers["Content-Type"] = mime
        for key, value in headers.items():
            self.headers[key.replace("_", "-")] = value
        self.read_sizes = []
        self.released = threading.Event()

    def close(self):
        super().close()
        self.released.set()

    def read(self, n=-1):
        self.read_sizes.append(n)
        return super().read(n)


class VideoRelayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = WorkspaceServer(("127.0.0.1", 0), None, Path("unused.html"))
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        cls.auth = {"Origin": cls.base, "X-Workspace-Token": cls.server.edit_token, "Content-Type": "application/json"}
        cls.url = "https://media.bilivideo.com/file.mp4?token=private"
        cls.track = {"platform": "bilibili", "url": cls.url,
                     "ticket": probe_ticket(cls.server.video_key, "bilibili", cls.url)}
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        mock = patch("video_resolver.build_opener")
        self.open = mock.start().return_value.open
        self.addCleanup(mock.stop)

    def request(self, path, status=200, headers=None, method="GET", data=None):
        req = Request(self.base + path, method=method, headers=headers or {}, data=data)
        try:
            res = urlopen(req, timeout=5)
        except HTTPError as exc:
            res = exc
        with res:
            self.assertEqual(res.code, status)
            return res.headers, res.read()

    def issue(self, data=None, status=200, **headers):
        _, body = self.request("/api/video/relay", status, {**self.auth, **headers}, "POST",
                               json.dumps(data if data is not None else self.track).encode())
        if status == 200:
            self.assertNotIn(b"private", body)
            path = json.loads(body)["path"]
            self.assertRegex(path, "^" + STREAM_PATH + "[a-zA-Z0-9_-]{32}$")
            return path

    def test_only_resolved_urls_can_be_issued_by_the_same_workspace(self):
        self.issue(status=403, Origin="https://untrusted.example")
        self.issue(status=403, **{"X-Workspace-Token": "not-the-token"})
        for item in ({"url": "https://example.com"}, {"sample": "other"}, {"sample": "flower", "url": self.url},
                     {**self.track, "url": "https://other.bilivideo.com/another.mp4"},
                     {**self.track, "ticket": ""}, {**self.track, "cookies": "browser"}):
            self.issue(item, 400)
        path = self.issue()
        self.request(path + "?next=anything", 410)
        self.request(path, 403, {"Sec-Fetch-Site": "cross-site"})
        self.request(path, 403, {"Origin": "https://untrusted.example"})
        self.request(path, 416, {"Range": "bytes=0-1,6-9"})
        self.request(path, 416, {"Range": "bytes=-"})
        self.request(path, 416, {"Range": "bytes=-0"})
        self.request(path, 416, {"Range": "bytes=9-2"})
        self.open.assert_not_called()

    def test_expiry_and_capacity(self):
        relay = self.server.video_relay
        with patch("video_relay.time") as clock:
            clock.monotonic.return_value = 100
            path = self.issue()
            for _ in range(MAX_HANDLES):
                latest = self.issue({"sample": "flower"})
            self.assertEqual(len(relay.sessions), MAX_HANDLES)
            self.request(path, 410)
            clock.monotonic.return_value = 100 + TTL
            self.request(latest, 410)
            relay.expire()
            self.assertFalse(relay.sessions)
        self.open.assert_not_called()

    def test_copied_url_loads_from_address_bar_and_keeps_audio_and_video_separate(self):
        for kind, mime in (("silent", "video/mp4"), ("audio", "audio/mp4")):
            result = {"id": "BV123", "platform": "bilibili", "page_url": "https://www.bilibili.com/video/BV123",
                      "sources": [{"url": "https://media.bilivideo.com/track.m4s?t=private", "kind": kind}]}
            key = self.server.video_catalog.register(result)["sources"][0]["source"]
            path = self.issue({"source": key})
            self.request(path, 403, {"Sec-Fetch-Site": "same-site"})
            self.request(path, 403, {"Sec-Fetch-Site": "none", "Origin": "https://other.example"})
            self.open.return_value = Upstream(mime="application/octet-stream", Content_Length="5")
            headers, _ = self.request(path, headers={"Sec-Fetch-Site": "none"})
            self.assertEqual(headers["Content-Type"], mime)
            self.assertEqual(self.open.call_args.args[0].get_header("Referer"), "https://www.bilibili.com/")
            self.assertIn("media-src 'self'", headers["Content-Security-Policy"])

    def test_partial_content_redirect_and_header_isolation(self):
        dest = "https://alt.bilivideo.com/clip.mp4"
        end = Upstream(206, b"12345", Content_Range="bytes 5-9/10", Content_Length="5",
                       Set_Cookie="no", Access_Control_Allow_Origin="*", X_Secret="no")
        self.open.side_effect = [Upstream(302, Location=dest), end]
        path = self.issue()
        with patch("sys.stderr", new_callable=io.StringIO) as log:
            headers, data = self.request(path, 206, {"Range": "bytes=5-", "Authorization": "no", "Cookie": "no",
                                                    "Referer": self.base + "/private", "Sec-Fetch-Site": "same-origin"})
            self.assertNotIn(path, log.getvalue())
        self.assertEqual(data, b"12345")
        self.assertEqual(headers["Content-Range"], "bytes 5-9/10")
        self.assertEqual(headers["Content-Length"], "5")
        self.assertEqual(headers["Accept-Ranges"], "bytes")
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(headers["Cross-Origin-Resource-Policy"], "same-origin")
        for key in ("Set-Cookie", "Access-Control-Allow-Origin", "X-Secret"):
            self.assertNotIn(key, headers)
        self.assertTrue(end.released.wait(2))
        for call, url in zip(self.open.call_args_list, (self.url, dest), strict=True):
            req = call.args[0]
            self.assertEqual(req.full_url, url)
            self.assertEqual(req.get_header("Range"), "bytes=5-")
            self.assertEqual(set(req.headers), {"Range", "User-agent", "Accept-encoding"})

    def test_head_bounded_stream_and_ignored_range(self):
        path = self.issue({"sample": "flower"})
        head = Upstream(Content_Length="5", Accept_Ranges="bytes")
        payload = b"v" * 200321
        body = Upstream(payload=payload, Content_Length=str(len(payload)))
        self.open.side_effect = [head, body]
        headers, data = self.request(path, method="HEAD")
        self.assertEqual((headers["Content-Length"], data, head.read_sizes), ("5", b"", []))
        req = self.open.call_args.args[0]
        self.assertEqual((req.full_url, req.get_method()), (RELAY_SAMPLE, "HEAD"))
        headers, data = self.request(path, headers={"Range": "bytes=0-"})
        self.assertEqual(data, payload)
        self.assertEqual(max(body.read_sizes), 65536)
        self.assertNotIn("Content-Range", headers)
        self.assertNotIn("Accept-Ranges", headers)

    def test_no_html_manifests_foreign_redirects_or_upstream_error_bodies(self):
        path = self.issue()
        for response, status in (
            (Upstream(302, Location="https://127.0.0.1:8443/private"), 502),
            (Upstream(302, Location="https://example.org/unrelated"), 502),
            (Upstream(200, mime="text/html"), 415),
            (Upstream(200, mime="application/vnd.apple.mpegurl"), 415),
            (Upstream(206, Content_Range="bytes 0-10/5"), 502),
            (Upstream(206, Content_Range="bytes 3-7/12"), 502),
            (Upstream(206, Content_Range="bytes 0-1/10", Content_Length="5"), 502),
            (Upstream(206, Content_Range="bad"), 502),
            (Upstream(403, b"private"), 403),
            (Upstream(416, Content_Range="bytes */10"), 416)
        ):
            with self.subTest(status=status):
                self.open.return_value = response
                headers, data = self.request(path, status, {"Range": "bytes=0-"})
                self.assertEqual(data, b"")
                # The client can receive Content-Length: 0 just before the
                # worker thread leaves the upstream response context.
                self.assertTrue(response.released.wait(2))
                if status == 416:
                    self.assertEqual(headers["Content-Range"], "bytes */10")
        sample = self.issue({"sample": "flower"})
        self.open.return_value = Upstream(302, Location="https://developer.mozilla.org/private")
        self.request(sample, 502)
