"""Douyin's public playback variants and platform download are separate."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_video_relay import Upstream
from tests.test_video_resolver import state
from video_download import VideoCatalog, inspect_source
from video_resolver import ResolveError, _load_public_formats, _media_url, extract


ID = "7194083013137829123"
PAGE = "https://www.douyin.com/video/" + ID
PLAY = "https://v11-weba.douyinvod.com/sample.mp4"
ORIGINAL = "https://v26-web.douyinvod.com/download.mp4"


def post(allowed=False):
    return {"aweme_id": ID, "desc": "Example", "video_control": {"allow_download": allowed},
            "video": {"width": 1920, "height": 1080,
                      "play_addr": {"url_list": [PLAY]}, "download_addr": {"url_list": [ORIGINAL]}}}


def parse(item, extra=""):
    return extract("douyin", PAGE, state("_ROUTER_DATA", {"data": [item]}) + extra)


class DouyinTests(unittest.TestCase):
    def test_disabled_original_does_not_discard_playback(self):
        item = post()
        info = parse(item)
        self.assertEqual(info["status"], "resolved")
        self.assertIs(info["platform_download_allowed"], False)
        self.assertEqual([(t["url"], t["label"]) for t in info["sources"]], [(PLAY, "playback")])
        self.assertNotIn(ORIGINAL, json.dumps(info))
        item = post(True)
        self.assertEqual({t["url"] for t in parse(item)["sources"]}, {ORIGINAL, PLAY})
        del item["video_control"]
        self.assertNotIn("platform_download_allowed", parse(item))
        self.assertEqual(len(parse(item)["sources"]), 2)

    def test_camel_case_and_nested_download_urls(self):
        body = {"awemeId": ID, "videoControl": {"allowDownload": False}, "video": {
            "bitRate": [{"playAddr": [{"src": PLAY}], "downloadAddr": [{"src": ORIGINAL}]}],
            "downloadAddr": {"urlList": [ORIGINAL]}}}
        info = parse(body)
        self.assertIs(info["platform_download_allowed"], False)
        self.assertEqual([t["url"] for t in info["sources"]], [PLAY])

    def test_no_player_is_not_a_download_variant(self):
        item = post()
        del item["video"]["play_addr"]
        info = parse(item, f'<meta property="og:video" content="{ORIGINAL}">')
        self.assertEqual((info["status"], info["sources"]), ("download_disabled", []))
        self.assertNotIn(ORIGINAL, json.dumps(info))

    @patch("video_resolver._public_media")
    def test_exact_player_persists_disabled_setting_in_either_direction(self, dynamic):
        for page_flag in [False, True]:
            item = post(page_flag)
            del item["video"]["play_addr"]
            dynamic.return_value = post(not page_flag)
            info = _load_public_formats(parse(item))
            self.assertIs(info["platform_download_allowed"], False)
            self.assertEqual([t["url"] for t in info["sources"]], [PLAY])
            self.assertEqual(info["_origin"], "https://open.douyin.com/")
        self.assertEqual(dynamic.call_count, 2)
        dynamic.return_value = {"aweme_id": ID, "video_control": {"allow_download": False}}
        fallback = _load_public_formats(parse(post(True)))
        self.assertEqual([t["url"] for t in fallback["sources"]], [PLAY])
        self.assertIs(fallback["platform_download_allowed"], False)
        dynamic.return_value = {**post(), "aweme_id": "999999"}
        self.assertFalse(_load_public_formats(extract("douyin", PAGE, ""))["sources"])

    @patch("video_resolver._public_media")
    def test_restrictions_win_over_playback_and_generic_tags(self, dynamic):
        extra = '<video src="' + PLAY + '"></video>'
        for changes in ({"status": {"is_private": True}}, {"status": {"is_delete": True}}, {"status": {"isDelete": True}},
                        {"is_paid_video": True}, {"video_control": {"allow_play": False, "allow_download": False}},
                        {"video": {**post()["video"], "is_drm": True}},
                        {"video": {**post()["video"], "is_encrypted": True}}):
            item = {**post(), **changes}
            info = _load_public_formats(parse(item, extra))
            self.assertEqual((info["status"], info["sources"]), ("denied", []))
        dynamic.assert_not_called()
        dynamic.return_value = {"restricted": True}
        self.assertFalse(_load_public_formats(parse(post()))["sources"])
        protected = post()
        protected["video"]["play_addr"]["is_encrypted"] = True
        protected["video"]["bit_rate"] = [{"gear_name": "pay_hd", "play_addr": {"url_list": [PLAY]}}]
        info = parse(protected, extra)
        self.assertEqual((info["status"], info["sources"]), ("restricted", []))

    def test_only_public_unencrypted_renditions(self):
        item = post()
        item["video"]["bit_rate"] = [
            {"gear_name": "pay_hd", "play_addr": {"url_list": [ORIGINAL]}},
            {"is_drm": True, "play_addr": {"url_list": [ORIGINAL]}},
            {"play_addr": {"url_list": [ORIGINAL], "is_encrypted": True}},
            {"play_addr": {"url_list": [{"src": ORIGINAL, "drm": True}]}},
            {"gear_name": "normal", "play_addr": {"url_list": [PLAY], "width": 1280, "height": 720}},
        ]
        sources = parse(item)["sources"]
        self.assertEqual([(s["url"], s["width"], s["height"]) for s in sources], [(PLAY, 1280, 720)])

    def test_known_douyin_cdn_shape_only(self):
        url = "https://v5-dy-ov-experiment.zjcdn.com/sample/video/tos/x"
        self.assertEqual(_media_url("douyin", url), url)
        for invalid in (url.replace("zjcdn.com", "zjcdn.com.example.org"), url.replace("video/tos", "other"),
                        url.replace("v5-dy-ov-experiment", "unrelated"), "https://dl.dlpanda.com/other"):
            with self.assertRaises(ResolveError):
                _media_url("douyin", invalid)
        with self.assertRaises(ResolveError):
            _media_url("tiktok", url)

    @unittest.skipUnless(shutil.which("ffprobe"), "requires ffprobe")
    @patch("video_resolver.build_opener")
    @patch("video_resolver._public_media")
    def test_playback_probe_and_local_save_with_owned_test_clip(self, player, opener):
        # No third-party video data is used in this test.
        clip = Path("dashboard/assets/playback-check.mp4").read_bytes()
        player.return_value = post()
        player.return_value["video"].update(width=640, height=360)
        source = opener.return_value.open
        source.side_effect = [Upstream(206, clip[:96], Content_Range=f"bytes 0-95/{len(clip)}", Content_Length="96"),
                              Upstream(200, clip, Content_Length=str(len(clip)))]
        with tempfile.TemporaryDirectory() as d:
            catalog = VideoCatalog(Path(d))
            response = catalog.register(_load_public_formats(extract("douyin", PAGE, "")))
            handle = response["sources"][0]["source"]
            self.assertTrue(inspect_source(catalog.get(handle))["ok"])
            saved = catalog.download({"source": handle}, lambda _: None)
            self.assertEqual((saved["width"], saved["height"]), (640, 360))
            self.assertEqual(Path(saved["path"]).read_bytes(), clip)
        for call in source.call_args_list:
            req = call.args[0]
            self.assertEqual(req.full_url, PLAY)
            self.assertEqual(req.get_header("Referer"), "https://open.douyin.com/")
            self.assertFalse(req.has_header("Cookie"))


if __name__ == "__main__":
    unittest.main()
