"""Public page fixtures and loopback endpoint. No platform or account connections."""
import json
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from video_resolver import ResolveError, extract, mobile_share_code, parse_input, probe_ticket, probe_video, resolve_video
from workspace_server import WorkspaceServer

BILI = "https://www.bilibili.com/video/BV1Nb411j7Y2/?p=2"
YT = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
TT = "https://www.tiktok.com/@example/video/123"
WX = "https://weixin.qq.com/sph/TEST"


def state(key, value):
    return f"<script>window.{key} = {json.dumps(value)};</script>"


class VideoResolverTests(unittest.TestCase):
    def test_mobile_links_are_original_and_optional(self):
        for url in (BILI, YT, TT, WX + "?private=value", "https://channels.weixin.qq.com/web/pages/feed",
                    "https://www.xiaohongshu.com/explore/1234", "https://xhslink.com/o/example?token=abc"):
            self.assertIsNone(mobile_share_code(url))
        with patch.dict("sys.modules", {"qrcode": None}):
            self.assertIsNone(mobile_share_code(WX))
        try:
            import qrcode
        except ImportError:
            return
        for link in (WX, "https://xhslink.com/o/example"):
            with patch.object(qrcode, "make", wraps=qrcode.make) as make:
                self.assertTrue(mobile_share_code("分享 " + link).startswith("data:image/svg+xml;base64,"))
                self.assertEqual(make.call_args.args, (link,))

    @patch("video_resolver.build_opener")
    def test_probe_is_bound_to_resolved_source_and_never_follows_an_external_hop(self, build):
        key = b"example"
        first = "https://v16-webapp-prime.tiktok.com/post.mp4"
        last = "https://v19.tiktokcdn.com/post.mp4"
        data = {"platform": "tiktok", "url": first, "ticket": probe_ticket(key, "tiktok", first)}
        for bad in ({"url": last}, {"platform": "douyin"}, {"ticket": "invalid"}):
            with self.assertRaises(ResolveError):
                probe_video({**data, **bad}, key)
        build.assert_not_called()
        opener = build.return_value
        def response(code, location):
            obj = MagicMock(code=code)
            obj.__enter__.return_value = obj
            obj.headers.get.return_value = location
            obj.headers.get_content_type.return_value = "video/mp4"
            return obj
        opener.open.return_value = response(302, "https://127.0.0.1/private")
        with self.assertRaises(ResolveError):
            probe_video(data, key)
        self.assertEqual(opener.open.call_count, 1)
        final = response(206, None)
        opener.open.side_effect = [response(302, last), final]
        self.assertEqual(probe_video(data, key), {"url": last, "http": 206, "hops": 1, "type": "video/mp4"})
        self.assertEqual(opener.open.call_args.args[0].get_header("Range"), "bytes=0-63")
        final.read.assert_not_called()

    def test_share_text_preserves_query_and_upgrades_short_link(self):
        self.assertEqual(parse_input("复制这条 http://xhslink.com/o/Test 分享"), ("xiaohongshu", "https://xhslink.com/o/Test"))
        self.assertEqual(parse_input("v.douyin.com/ABC/"), ("douyin", "https://v.douyin.com/ABC/"))
        self.assertEqual(parse_input("https://www.douyin.com/?modal_id=123456789")[1],
                         "https://www.douyin.com/video/123456789")
        self.assertEqual(parse_input("看看" + BILI + "。")[1], BILI)
        self.assertEqual(parse_input("https://youtu.be/jNQXAC9IVRw?t=30#share")[0], "youtube")
        for link in ["https://b23.tv/test", "https://vt.tiktok.com/test", WX, TT]:
            self.assertEqual(parse_input(link)[1], link)

    @patch("video_resolver._read_page")
    def test_input_guards(self, read):
        for val in ("file:///etc/hosts", "http://127.0.0.1/test", "https://localhost/x",
                    "https://www.youtube.com.fake.test/y", "https://www.youtube.com@127.0.0.1/",
                    "https://www.youtube.com:8000/a", "https://b23.tv\\@localhost/a",
                    "https://user@b23.tv/test", "https://weixin.qq.com/other",
                    "https://evil.test/x " + BILI, None, "bad", ""):
            with self.subTest(val=val), self.assertRaises(ResolveError):
                resolve_video(val)
        read.assert_not_called()

    @patch("video_resolver._read_page")
    def test_validate_each_redirect_and_stop_loops(self, read):
        for dest in ["https://127.0.0.1/x", "//example.org/example", "https://www.tiktok.com/", WX]:
            read.reset_mock()
            read.return_value = dest, ""
            self.assertEqual(resolve_video(WX)["status"], "redirect")
            self.assertEqual(read.call_count, 1)
        read.side_effect = [("https://channels.weixin.qq.com/finder-preview/pages/sph?id=TEST", ""),
                            (None, "<title>视频号</title>")]
        r = resolve_video(WX)
        self.assertEqual((r["status"], r["id"], r["sources"]), ("preview", "TEST", []))
        self.assertIn("/finder-preview/pages/", r["page_url"])

    def test_wechat_only_public_file_not_cover_or_player(self):
        metadata = '<meta property="og:video" content="https://channels.weixin.qq.com/player">'
        body = metadata + '<video poster="cover.jpg"><source src="https://finder.video.qq.com/a.mp4"></video>'
        self.assertEqual(len(extract("wechat", WX, body)["sources"]), 1)
        protected = state("__INITIAL_STATE__", {"encrypted": True, "videoUrl": "https://finder.video.qq.com/no.mp4"})
        self.assertEqual(extract("wechat", WX, protected + metadata)["status"], "preview")

    def test_tiktok_dedup_and_mismatched_ids(self):
        url = "https://v16-webapp-prime.tiktok.com/stream?x=1&y=2"
        item = {"id": "123", "desc": "Test", "video": {"playAddr": url, "bitrateInfo": [
            {"CodecType": "h264", "Bitrate": 450000, "PlayAddr": {"Width": 640, "Height": 360,
             "UrlList": [url, "https://evil.test/1.mp4", "javascript:alert(1)", "https://bad.tiktok.com.example.com/1"]}}]}}
        payload = {"__DEFAULT_SCOPE__": {"webapp.video-detail": {"itemInfo": {"itemStruct": item}}}}
        body = '<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">' + json.dumps(payload) + '</script>'
        r = extract("tiktok", TT, body)
        self.assertEqual(len(r["sources"]), 1)
        self.assertEqual((r["sources"][0]["url"], r["sources"][0]["height"]), (url, 360))
        self.assertFalse(extract("tiktok", TT + "4", body)["sources"])

    def test_douyin_two_known_page_shapes(self):
        link = "https://www.douyin.com/video/321"
        video = {"play_addr": {"url_list": ["https://v.douyinvod.com/a.mp4"]}}
        a = {"aweme_id": "321", "video": video}
        b = {"awemeId": "321", "video": {"playAddr": [{"src": "https://v.douyinvod.com/a.mp4"}]}}
        for body in [state("_ROUTER_DATA", {"item_list": [a]}),
                     '<script id="RENDER_DATA">' + quote(json.dumps({"detail": b})) + "</script>"]:
            self.assertEqual(extract("douyin", link, body)["sources"][0]["url"], video["play_addr"]["url_list"][0])

    def test_xiaohongshu_only_the_selected_note(self):
        key = "ab" * 12
        url = "https://www.xiaohongshu.com/discovery/item/" + key
        track = {"masterUrl": "//sns-video-hw.xhscdn.com/v.mp4", "backupUrls": ["https://a.xhscdn.com/b.mp4"]}
        note = {"title": "undefined", "video": {"media": {"stream": {"h264": [track]}}}}
        body = state("__INITIAL_STATE__", {"prop": None, "note": {"noteDetailMap": {key: {"note": note}}}}).replace("null", "undefined")
        data = extract("xiaohongshu", url, body)
        self.assertEqual(data["title"], "undefined")
        self.assertEqual(len(data["sources"]), 2)
        self.assertFalse(extract("xiaohongshu", url.replace(key, "1" * 24), body)["sources"])

    def test_youtube_only_plain_urls_and_correct_track_type(self):
        def stream(file, mime):
            return {"url": "https://a.googlevideo.com/" + file, "mimeType": mime}
        data = {"streamingData": {"formats": [stream("main", "video/mp4"), {"signatureCipher": "opaque"}],
                    "adaptiveFormats": [stream("sound", "audio/mp4"), stream("picture", "video/mp4")]}}
        sources = extract("youtube", YT, state("ytInitialPlayerResponse", data))["sources"]
        self.assertEqual([s["kind"] for s in sources], ["video", "silent", "audio"])
        data["playabilityStatus"] = {"status": "LOGIN_REQUIRED"}
        self.assertEqual(extract("youtube", YT, state("ytInitialPlayerResponse", data))["status"], "login")

    @patch("video_resolver._read_page")
    def test_bili_resolves_the_right_part_and_orders_tracks(self, read):
        body = state("__INITIAL_STATE__", {"videoData": {"cid": 11, "pages": [{"cid": 11}, {"cid": 22}]}})
        body += state("__playinfo__", {"data": {"dash": {"video": [{"baseUrl": "https://v.bilivideo.com/a.m4s"}],
                "audio": [{"base_url": "https://v.bilivideo.com/s.m4s"}]}}})
        read.side_effect = [(None, body), (None, '{"data":{"durl":[{"url":"https://v.bilivideo.com/b.mp4"}]}}')]
        result = resolve_video(BILI)
        self.assertIn("cid=22&", read.call_args.args[0])
        self.assertEqual(result["cid"], 22)
        self.assertEqual([s["kind"] for s in result["sources"]], ["video", "silent", "audio"])
        self.assertEqual(extract("bilibili", BILI, "<title>验证码_哔哩哔哩</title>")["status"], "verify")

    def test_bili_durl_split_files_are_not_whole_videos(self):
        body = state("__playinfo__", {"data": {"durl": [{"url": "https://v.bilivideo.com/a.mp4"},
                                                          {"url": "https://v.bilivideo.com/b.mp4"}]}})
        self.assertEqual([s["kind"] for s in extract("bilibili", BILI, body)["sources"]], ["fragment"] * 2)

    @patch("video_resolver._read_page", return_value=(None, "<title>视频号</title>"))
    def test_endpoint_origin_token_input_and_selftest(self, read):
        server = WorkspaceServer(("127.0.0.1", 0), None, Path("unused.html"))
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        headers = {"Content-Type": "application/json", "X-Workspace-Token": server.edit_token, "Origin": base}
        def send(data, override=None):
            return urlopen(Request(base + "/api/video/resolve", data=json.dumps(data).encode(),
                                   headers={**headers, **(override or {})}), timeout=4)
        for data, overrides, status in [({"url": WX}, {"Origin": "https://evil.test"}, 403),
                                        ({"url": WX}, {"X-Workspace-Token": "bad"}, 403),
                                        ({"url": WX, "headers": {}}, {}, 400),
                                        ({"url": "https://localhost/"}, {}, 400)]:
            with self.assertRaises(HTTPError) as error:
                send(data, overrides)
            self.assertEqual(error.exception.code, status)
            error.exception.close()
        read.assert_not_called()
        with send({"url": WX}) as r:
            self.assertEqual(json.load(r)["status"], "preview")
            self.assertEqual(r.headers["Cache-Control"], "no-store")
        with urlopen(base + "/api/video/playback-check.mp4") as r:
            self.assertEqual(r.headers.get_content_type(), "video/mp4")
            self.assertEqual(r.read(8)[4:], b"ftyp")
