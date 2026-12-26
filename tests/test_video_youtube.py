"""Offline fixtures for native YouTube formats and opt-in public copies."""

import json
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

from tests.test_video_relay import Upstream
from tests.test_video_resolver import state
from video_commons import _file, public_copy
from video_download import VideoCatalog, inspect_source
from video_resolver import ResolveError, _media_url, extract, parse_input, resolve_video
from workspace_server import WorkspaceServer


ID = "AbCdEf_23-4"
URL = "https://www.youtube.com/watch?v=" + ID
ROOT = "https://upload.wikimedia.org/wikipedia/commons/transcoded/c/c8/Experiment.webm/Experiment.webm."
FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def fixture():
    metadata = {
        "Credit": f'<a href="{URL}&amp;t=4">original</a>',
        "Artist": '<a href="https://example.org">A &amp; B</a>',
        "ObjectName": "Test film",
        "License": "cc-by-3.0",
        "LicenseUrl": "https://creativecommons.org/licenses/by/3.0",
        "LicenseShortName": "CC BY 3.0",
    }
    return {
        "ns": 6, "pageid": 123, "title": "File:Experiment.webm", "imagerepository": "local",
        "videoinfo": [{
            "mime": "video/webm", "descriptionurl": "https://commons.wikimedia.org/wiki/File:Experiment.webm",
            "extmetadata": {key: {"value": raw} for key, raw in metadata.items()},
            "derivatives": [{"transcodekey": f"{h}p.vp9.webm", "width": w, "height": h,
                             "src": ROOT + f"{h}p.vp9.webm"} for w, h in [(1920, 1080), (854, 480)]],
        }],
        "transcodestatus": {
            "720p.vp9.webm": {"time_success": "20260101000000", "state": "4", "error": "", "final_bitrate": "87654"},
            "360p.vp9.webm": {"time_success": None, "state": "1"},
            "2160p.vp9.webm": {"time_success": "20260101000000", "state": "4", "error": "failed"},
            "../unsafe": {"time_success": "20260101000000", "state": "4"},
        }
    }


def guest():
    return state("ytInitialPlayerResponse", {"playabilityStatus": {
        "status": "LOGIN_REQUIRED", "reason": "Sign in to confirm you’re not a bot"
    }})


class YouTubeTests(unittest.TestCase):
    def test_canonical_single_video_links(self):
        for ref in [URL + "&list=test", "https://youtu.be/" + ID + "?si=secret", "https://m.youtube.com/shorts/" + ID,
                    "https://www.youtube-nocookie.com/embed/" + ID, "https://youtube.com/live/" + ID + "?t=3"]:
            with self.subTest(ref=ref):
                self.assertEqual(parse_input("分享 " + ref), ("youtube", URL))
        for ref in [URL + "&v=Z" + ID[1:], "https://youtu.be/" + ID + "/fake",
                    "https://youtube.com/@someaccount", "https://www.youtube.com/playlist?list=" + ID,
                    "https://www.youtube.com/watch?v=abcdefghijkl", "https://youtube.com/shorts/123"]:
            with self.assertRaisesRegex(ResolveError, "invalid"):
                parse_input(ref)

    @patch("video_resolver._public_media")
    @patch("video_resolver._read_page")
    def test_no_automatic_third_party_lookup_or_embed(self, read, browser):
        for text in ["Sign in to confirm you’re not a bot", "ログインして bot ではないことを確認してください", "请登录，以便我们确认你不是聊天机器人"]:
            read.reset_mock()
            body = state("ytInitialPlayerResponse", {"playabilityStatus": {"status": "LOGIN_REQUIRED", "reason": text}})
            read.side_effect = [(None, body), (None, json.dumps({
                "provider_name": "YouTube", "type": "video", "title": "Public title", "author_name": "Author",
                "html": "<iframe src='https://example.org/other'></iframe>"}))]
            info = resolve_video("https://youtu.be/" + ID + "?si=secret")
            self.assertEqual((info["id"], info["status"], info["sources"]), (ID, "guest_check", []))
            self.assertTrue(info["metadata_available"])
            self.assertEqual(info["title"], "Public title")
            self.assertEqual(read.call_count, 2)
            urls = [call.args[0] for call in read.call_args_list]
            self.assertTrue(all(urlsplit(u).hostname == "www.youtube.com" and "secret" not in u for u in urls))
            self.assertEqual(parse_qs(urlsplit(urls[-1]).query)["url"], [URL])
            self.assertNotIn("iframe", json.dumps(info))
        browser.assert_not_called()

    @patch("video_resolver._public_media")
    @patch("video_resolver._read_page")
    def test_dynamic_formats_only_for_empty_public_page_and_exact_video(self, read, browser):
        read.return_value = None, "<title>Open demo</title>"
        track = {"mimeType": "video/mp4", "url": "https://cdn.googlevideo.com/video", "height": 720}
        response = {"playabilityStatus": {"status": "OK"}, "videoDetails": {"videoId": ID},
                    "streamingData": {"adaptiveFormats": [track, {**track, "url": "https://example.org/file"}]}}
        browser.return_value = response
        result = resolve_video(URL)
        browser.assert_called_once_with("youtube", ID)
        self.assertEqual([(s["url"], s["height"]) for s in result["sources"]], [(track["url"], 720)])
        for meta in [{}, {"videoId": "jNQXAC9IVRw"}]:
            browser.return_value = {**response, "videoDetails": meta}
            self.assertFalse(resolve_video(URL)["sources"])
        browser.return_value = {**response, "playabilityStatus": {"status": "LOGIN_REQUIRED"}}
        result = resolve_video(URL)
        self.assertEqual((result["status"], result["sources"]), ("login", []))
        browser.reset_mock()
        for data in [response, {"playabilityStatus": {"status": "UNPLAYABLE"}},
                     {"streamingData": {"adaptiveFormats": [{"signatureCipher": "opaque"}]}}]:
            read.return_value = None, state("ytInitialPlayerResponse", data)
            resolve_video(URL)
        browser.assert_not_called()

    @patch("video_resolver._read_page")
    def test_metadata_failure_preserves_reason_and_no_fake_formats(self, read):
        read.side_effect = [(None, guest()), ResolveError("network")]
        result = resolve_video(URL)
        self.assertEqual(result["status"], "guest_check")
        self.assertFalse(result.get("metadata_available"))
        self.assertFalse(result["sources"])

    def test_no_other_id_or_restricted_media(self):
        raw = {"videoDetails": {"videoId": "jNQXAC9IVRw"}, "streamingData": {
            "formats": [{"url": "https://v.googlevideo.com/other.mp4"}]}}
        self.assertEqual(extract("youtube", URL, state("ytInitialPlayerResponse", raw))["status"], "missing")
        data = {"streamingData": {"serverAbrStreamingUrl": "https://v.googlevideo.com/stream"}}
        self.assertEqual(extract("youtube", URL, state("ytInitialPlayerResponse", data))["status"], "restricted")

    def test_requested_sizes_and_default_audio_keep_priority(self):
        other = [{"mimeType": "audio/mp4", "url": f"https://v.googlevideo.com/dub{i}",
                  "audioTrack": {"audioIsDefault": False}} for i in range(80)]
        video = [{"mimeType": 'video/mp4; codecs="avc1"', "url": f"https://v.googlevideo.com/v{h}", "height": h}
                 for h in (480, 720, 1080)]
        audio = {"mimeType": "audio/mp4", "url": "https://v.googlevideo.com/default",
                 "audioTrack": {"audioIsDefault": True}}
        raw = {"videoDetails": {"videoId": ID}, "streamingData": {"adaptiveFormats": other + video + [audio]}}
        result = extract("youtube", URL, state("ytInitialPlayerResponse", raw))
        self.assertEqual([s["height"] for s in result["sources"]], [1080, 720, 480, 0])
        self.assertEqual(result["sources"][-1]["url"], audio["url"])

    @unittest.skipUnless(FFMPEG, "FFmpeg tools required")
    @patch("video_resolver._read_page")
    @patch("video_resolver.build_opener")
    def test_native_adaptive_formats_save_three_exact_sizes_with_audio(self, build, read):
        # Simulate the upstream page and HTTP payloads only. Parse, pair, mux,
        # and decode real local streams so a silent or resized file fails.
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sizes = [(854, 480), (1280, 720), (1920, 1080)]
            base = "https://v.googlevideo.com/videoplayback?id="
            tracks = [{"mimeType": 'audio/mp4; codecs="mp4a.40.2"', "url": base + "audio",
                       "audioTrack": {"audioIsDefault": True}}]
            ffmpeg = ["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-threads", "2"]
            audio = root / "audio.m4a"
            subprocess.run([*ffmpeg, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono",
                            "-t", "1.5", "-c:a", "aac", str(audio)], check=True)
            payloads = {base + "audio": ("audio/mp4", audio.read_bytes())}
            for w, h in sizes:
                clip = root / f"{h}.mp4"
                subprocess.run([*ffmpeg, "-f", "lavfi", "-i", f"color=size={w}x{h}:rate=4",
                                "-t", "1.5", "-c:v", "libx264", "-preset", "ultrafast",
                                "-threads", "2", str(clip)], check=True)
                tracks.append({"mimeType": 'video/mp4; codecs="avc1.640028"', "url": base + str(h),
                               "width": w, "height": h, "qualityLabel": f"{h}p"})
                payloads[base + str(h)] = ("video/mp4", clip.read_bytes())

            def reply(request, **kwargs):
                mime, raw = payloads[request.full_url]
                self.assertIsNone(request.get_header("Cookie"))
                return Upstream(200, raw, mime=mime, Content_Length=str(len(raw)))

            build.return_value.open.side_effect = reply
            read.return_value = None, state("ytInitialPlayerResponse", {
                "playabilityStatus": {"status": "OK"}, "videoDetails": {"videoId": ID},
                "streamingData": {"adaptiveFormats": tracks}})
            catalog = VideoCatalog(root)
            data = catalog.register(resolve_video(URL))
            self.assertEqual((data["platform"], data["status"]), ("youtube", "resolved"))
            read.assert_called_once()
            audio_key = next(t["source"] for t in data["sources"] if t["kind"] == "audio")
            for w, h in sizes:
                with self.subTest(height=h):
                    video = next(t for t in data["sources"] if t["height"] == h)
                    self.assertEqual(video["kind"], "silent")
                    steps = []
                    output = catalog.download({"source": video["source"], "audio": audio_key}, steps.append)
                    self.assertIn("merge", [s["stage"] for s in steps])
                    self.assertEqual((output["width"], output["height"], output["video"], output["audio"]),
                                     (w, h, "h264", "aac"))
                    self.assertEqual(output["file"], f"youtube-{ID}-{w}x{h}.mp4")
                    subprocess.run([*ffmpeg, "-i", output["path"], "-map", "0:v:0", "-map", "0:a:0",
                                    "-f", "null", "-"], check=True)
            # A CDN returning a lower resolution must not publish a fallback file.
            payloads[base + "1080"] = payloads[base + "480"]
            top = next(t["source"] for t in data["sources"] if t["height"] == 1080)
            before = set(root.iterdir())
            with self.assertRaisesRegex(ResolveError, "resolution_mismatch"):
                catalog.download({"source": top, "audio": audio_key}, lambda _: None)
            self.assertEqual(set(root.iterdir()), before)

    @patch("video_commons._read_page")
    def test_exact_source_credit_and_transcode_status(self, lookup):
        lookup.return_value = None, json.dumps({"batchcomplete": True, "query": {"pages": [fixture()]}})
        result = public_copy(ID)
        self.assertEqual(result["platform"], "commons")
        self.assertEqual(result["credit"]["youtube_url"], URL)
        self.assertEqual(result["credit"]["author"], "A & B")
        self.assertEqual(result["credit"]["license"], "CC BY 3.0")
        self.assertEqual({s["url"] for s in result["sources"]},
                         {ROOT + f"{n}p.vp9.webm" for n in (480, 720, 1080)})
        endpoint = urlsplit(lookup.call_args.args[0])
        self.assertEqual(endpoint.hostname, "commons.wikimedia.org")
        self.assertEqual(parse_qs(endpoint.query)["geuquery"], [URL.removeprefix("https://")])

    def test_reject_unrelated_files_html_license_conflicts_and_redirects(self):
        for key, value in [
            ("Credit", f'<a href="https://other.example.com/?v={ID}">source</a>'),
            ("Credit", f'<a href="{URL}">one</a><a href="https://youtu.be/jNQXAC9IVRw">two</a>'),
            ("Credit", f'<a href="https://www.youtube.com.evil.example/watch?v={ID}">source</a>'),
            ("Credit", f'<a href="{URL}0">wrong suffix</a>'),
            ("License", "unknown"), ("LicenseUrl", "https://other.example.com/licenses/by/3.0"),
            ("LicenseUrl", "https://creativecommons.org/licenses/by-sa/3.0"), ("Restrictions", "restricted"),
        ]:
            item = fixture()
            item["videoinfo"][0]["extmetadata"][key] = {"value": value}
            with self.subTest(key=key, value=value):
                self.assertIsNone(_file(ID, item))
        item = fixture()
        item["videoinfo"][0]["descriptionurl"] = "https://example.org/wiki/File:Experiment.webm"
        self.assertIsNone(_file(ID, item))
        for u in [ROOT.replace("upload.", "foreign.upload."), ROOT.replace("/c/c8/", "/../c8/"),
                  ROOT.replace("/Experiment.webm/", "/different.webm/"),
                  ROOT.replace("Experiment.webm", "%2e%2e"), ROOT.replace("Experiment.webm", "A%2fB")]:
            with self.assertRaises(ResolveError):
                _media_url("commons", u + "720p.vp9.webm")
        with self.assertRaises(ResolveError):
            _media_url("youtube", ROOT + "720p.vp9.webm")

    @patch("video_commons._read_page")
    def test_no_copy_and_invalid_inputs(self, read):
        for value in (None, 0, "", URL, ID+"?q=bad", ID+"/"):
            with self.assertRaisesRegex(ResolveError, "invalid"):
                public_copy(value)
        read.assert_not_called()
        read.return_value = None, '{"batchcomplete":true}'
        with self.assertRaisesRegex(ResolveError, "no_copy"):
            public_copy(ID)
        self.assertEqual(read.call_count, 2)
        read.return_value = "https://elsewhere.example", ""
        with self.assertRaisesRegex(ResolveError, "upstream"):
            public_copy(ID)

    @patch("video_commons._read_page")
    def test_explicit_lookup_loopback_requires_origin_token_and_exact_parameters(self, read):
        server = WorkspaceServer(("127.0.0.1", 0), None, Path("unused.html"))
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        params = {"catalog": "commons", "youtube_id": ID}
        def send(body, **headers):
            auth = {"Content-Type": "application/json", "X-Workspace-Token": server.edit_token, "Origin": base}
            req = Request(base + "/api/video/resolve", data=json.dumps(body).encode(), headers={**auth, **headers})
            with urlopen(req, timeout=4) as res:
                return json.load(res)
        for body, extra, code in [(params, {"Origin": "https://external.example"}, 403),
                                  (params, {"X-Workspace-Token": "wrong"}, 403),
                                  ({**params, "url": URL}, {}, 400), ({**params, "catalog": "bad"}, {}, 400)]:
            with self.assertRaises(HTTPError) as err:
                send(body, **extra)
            self.assertEqual(err.exception.code, code)
            err.exception.close()
        read.assert_not_called()
        read.return_value = None, json.dumps({"batchcomplete": True, "query": {"pages": [fixture()]}})
        data = send(params)
        self.assertEqual(data["platform"], "commons")
        item = server.video_catalog.get(data["sources"][0]["source"])
        self.assertEqual((item.origin, item.platform), ("", "commons"))

    @unittest.skipUnless(FFMPEG, "FFmpeg tools required")
    @patch("video_resolver.build_opener")
    def test_webm_header_original_and_optional_conversion(self, build):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            clip = root / "clip.webm"
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "color=size=854x480:rate=4",
                            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "1.5", "-c:v", "libvpx-vp9",
                            "-threads", "2", "-c:a", "libopus", str(clip)], check=True)
            raw = clip.read_bytes()
            def response():
                return Upstream(200, raw, mime="video/webm", Content_Length=str(len(raw)))
            build.return_value.open.side_effect = [response(), response(), response(), response()]
            catalog = VideoCatalog(root)
            result = catalog.register(_file(ID, fixture()))
            key = next(t["source"] for t in result["sources"] if t["label"] == "480p")
            wrong = next(t["source"] for t in result["sources"] if t["label"] == "1080p")
            self.assertEqual(inspect_source(catalog.get(wrong))["error"], "resolution_mismatch")
            probe = inspect_source(catalog.get(key))
            self.assertEqual((probe["media"]["width"], probe["media"]["audio"]), (854, "opus"))
            self.assertEqual(build.return_value.open.call_args.args[0].get_header("Range"), "bytes=0-8191")
            for invalid in (True, "unsafe", "", None):
                with self.assertRaisesRegex(ResolveError, "invalid"):
                    catalog.download({"source": key, "convert": invalid}, lambda _: None)
            original = catalog.download({"source": key}, lambda _: None)
            self.assertEqual(Path(original["path"]).read_bytes(), raw)
            steps = []
            output = catalog.download({"source": key, "convert": "mp4"}, steps.append)
            self.assertIn("convert", [s["stage"] for s in steps])
            self.assertEqual((output["width"], output["height"], output["audio"], output["video"]),
                             (854, 480, "aac", "h264"))
            self.assertEqual(Path(output["file"]).suffix, ".mp4")
