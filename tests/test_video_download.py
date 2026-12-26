"""Exercise downloads against in-memory CDN responses, including real local muxing."""
import json
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from tests.test_video_relay import Upstream
from tests.test_video_resolver import BILI, YT, state
from video_download import CATALOG_TTL, VideoCatalog, _receive, inspect_source
from video_resolver import ResolveError, _load_public_formats, extract
from workspace_server import WorkspaceServer

CLIP = Path('dashboard/assets/playback-check.mp4').read_bytes()
VIDEO = 'https://media.bilivideo.com/item.m4s?token=private'
AUDIO = 'https://media.bilivideo.com/audio.m4s?token=private'


def post():
    return {'platform': 'bilibili', 'id': 'BV1Nb411j7Y2', 'cid': 22, 'page_url': BILI,
            'sources': [{'url': VIDEO, 'kind': 'silent'}, {'url': AUDIO, 'kind': 'audio'}]}


def payload(content=CLIP, **kwargs):
    return Upstream(payload=content, Content_Length=str(len(content)), **kwargs)


def part(start, stop, total=len(CLIP)):
    return payload(CLIP[start:stop], code=206, Content_Range=f'bytes {start}-{stop-1}/{total}')


class VideoDownloadTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.catalog = VideoCatalog(self.folder)
        self.video, self.audio = [t['source'] for t in self.catalog.register(post())['sources']]
        opener = patch('video_resolver.build_opener')
        self.open = opener.start().return_value.open
        self.addCleanup(opener.stop)

    def test_guard_arbitrary_urls_cross_post_audio_and_expiration(self):
        other = self.catalog.register(post())['sources'][1]['source']
        for params in [{'url': VIDEO}, {'source': VIDEO}, {'source': self.video, 'path': '/tmp/foo'},
                       {'source': self.video, 'audio': other}, {'source': self.audio, 'audio': self.audio}]:
            with self.subTest(params=params), self.assertRaises(ResolveError):
                self.catalog.download(params, lambda _: None)
        with patch('video_download.time.monotonic', return_value=10**10 + CATALOG_TTL):
            self.catalog.expire()
            self.assertFalse(self.catalog.entries)
            with self.assertRaisesRegex(ResolveError, 'expired'):
                self.catalog.get(self.video)
        self.open.assert_not_called()

    def test_probe_follows_redirect_and_checks_media_not_just_mime(self):
        dest = 'https://alt.bilivideo.com/final.m4s'
        self.open.side_effect = [Upstream(302, Location=dest), part(0, 96),
                                 payload(b'<html>sign in</html>'), payload(mime='text/html'), Upstream(403)]
        source = self.catalog.get(self.video)
        report = inspect_source(source)
        self.assertTrue(report['ok'])
        self.assertEqual((report['url'], report['size'], report['hops']), (dest, len(CLIP), 1))
        for call in self.open.call_args_list:
            req = call.args[0]
            self.assertEqual(req.get_header('Referer'), 'https://www.bilibili.com/')
            self.assertEqual(req.get_header('Range'), 'bytes=0-95')
            self.assertFalse(req.has_header('Cookie'))
        for expected in ['not_media', 'not_media', 'denied']:
            self.assertEqual(inspect_source(source)['error'], expected)

    def test_range_response_resume_and_reject_missing_bytes(self):
        source = self.catalog.get(self.video)
        dest = self.folder / 'media'
        self.open.side_effect = [part(0, 128), part(128, len(CLIP))]
        _receive(source, dest, lambda *_: None)
        self.assertEqual(dest.read_bytes(), CLIP)
        self.assertEqual(self.open.call_args.args[0].get_header('Range'), 'bytes=128-')
        for index, series in enumerate(([Upstream(200, CLIP, Content_Length=str(len(CLIP)+20))],
                                       [part(0, 128), part(129, len(CLIP))],
                                       [part(0, 128), part(128, 300, len(CLIP)+1)],
                                       [part(0, 128), payload()])):
            self.open.side_effect = series
            with self.assertRaisesRegex(ResolveError, 'incomplete'):
                _receive(source, self.folder / str(index), lambda *_: None)

    @unittest.skipUnless(shutil.which('ffprobe'), 'ffprobe required')
    def test_atomic_files_cancel_and_bad_download_cleanup(self):
        self.open.side_effect = [payload(), payload(), payload(), payload(b'1234ftypbad'), payload(b'<html>')]
        def save(emit=lambda _: None):
            return self.catalog.download({'source': self.video}, emit)
        def cancel(event):
            if event['stage'] == 'publishing':
                raise BrokenPipeError
        with self.assertRaises(BrokenPipeError):
            save(cancel)
        self.assertEqual(list(self.folder.iterdir()), [])
        a, b = save(), save()
        self.assertNotEqual(a['path'], b['path'])
        self.assertEqual(Path(a['path']).read_bytes(), CLIP)
        self.assertEqual(a['width'], 640)
        self.assertTrue(a['file'].endswith('-silent.mp4'))
        self.assertTrue(b['file'].endswith(' (2).mp4'))
        for why in ('invalid_file', 'not_media'):
            with self.assertRaisesRegex(ResolveError, why):
                save()
        self.assertEqual(len(list(self.folder.iterdir())), 2)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg suite required')
    def test_loopback_auth_ndjson_merge_with_real_silent_audio(self):
        server = WorkspaceServer(('127.0.0.1', 0), None, Path('unused.html'))
        self.addCleanup(server.server_close)
        server.video_catalog = self.catalog
        server.video_folders.folder = self.folder
        server.video_folders.key = 'test-choice'
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        base = f'http://127.0.0.1:{server.server_port}'
        def send(data, **extra):
            headers = {'Origin': base, 'X-Workspace-Token': server.edit_token, 'Content-Type': 'application/json', **extra}
            req = Request(base+'/api/video/download', headers=headers, data=json.dumps({"folder_id": "test-choice", **data}).encode())
            with urlopen(req, timeout=12) as res:
                self.assertEqual(res.headers.get_content_type(), 'application/x-ndjson')
                return [json.loads(line) for line in res]
        data = {'source': self.video, 'audio': self.audio}
        for headers in ({'Origin': 'https://untrusted.example'}, {'X-Workspace-Token': 'bad'}):
            with self.assertRaises(HTTPError) as err:
                send(data, **headers)
            self.assertEqual(err.exception.code, 403)
            err.exception.close()
        self.assertEqual(send({'url': VIDEO})[-1], {'stage': 'error', 'error': 'invalid'})
        self.open.assert_not_called()
        duration = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                            '-of', 'csv=p=0', 'dashboard/assets/playback-check.mp4'], text=True).strip()
        sound = self.folder / 'tone.m4a'
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=mono',
                        '-t', duration, '-c:a', 'aac', str(sound)], check=True)
        self.open.side_effect = [payload(), payload(sound.read_bytes(), mime='audio/mp4')]
        events = send(data)
        self.assertNotIn('token=private', json.dumps(events))
        self.assertEqual([e['stage'] for e in events],
                         ['starting', 'video', 'audio', 'verify', 'merge', 'publishing', 'saved'])
        info = events[-1]
        self.assertEqual((info['video'], info['audio'], info['width']), ('h264', 'aac', 640))
        self.assertEqual(Path(info['path']).parent, self.folder)
        with urlopen(Request(base + info['local'], headers={'Range': 'bytes=0-63'}), timeout=5) as response:
            self.assertEqual(response.code, 206)
            self.assertEqual(response.read(), Path(info['path']).read_bytes()[:64])
        self.assertEqual(Path(info['path']).stat().st_size, info['size'])

    @patch('video_resolver._public_media')
    def test_douyin_multiple_formats_filter_and_denial(self, meta):
        page = 'https://www.douyin.com/video/123456'
        rates = [{'bit_rate': 200000, 'gear_name': gear, 'play_addr': {
            'width': width, 'height': height, 'url_list': [f'https://v.douyinvod.com/{height}.mp4']}}
            for width, height, gear in [(1920, 1080, 'hd'), (1280, 720, 'hd'), (854, 480, 'sd'), (3840, 2160, 'pay_hd')]]
        meta.return_value = {'aweme_id': '123456', 'video': {'bit_rate': rates}}
        data = _load_public_formats(extract('douyin', page, ''))
        self.assertEqual([s['height'] for s in data['sources']], [1080, 720, 480])
        self.assertEqual(self.catalog.get(self.catalog.register(data)['sources'][0]['source']).origin,
                         'https://open.douyin.com/')
        meta.return_value = {'denied': True}
        result = _load_public_formats(data)
        self.assertEqual((result['status'], result['sources']), ('download_disabled', []))

    def test_public_youtube_adaptive_formats_and_restricted_sources(self):
        def read(streams):
            return extract('youtube', YT, state('ytInitialPlayerResponse', {'playabilityStatus': {'status': 'OK'},
                           'streamingData': {'adaptiveFormats': streams}}))
        tracks = [{'url': f'https://v.googlevideo.com/clip{h}', 'width': w, 'height': h, 'fps': 30,
                   'contentLength': '2048', 'mimeType': 'video/mp4; codecs="avc1"'}
                  for w,h in [(854, 480), (1280, 720), (1920, 1080)]]
        protected = [{'url': 'https://v.googlevideo.com/private', 'drmFamilies': ['private']},
                     {'signatureCipher': 'opaque'}]
        result = read(tracks + protected + [{'url': 'https://v.googlevideo.com/musicless', 'mimeType': 'audio/mp4'}])
        self.assertEqual([t['height'] for t in result['sources']], [1080, 720, 480, 0])
        self.assertEqual(result['sources'][0]['size'], 2048)
        self.assertEqual(result['sources'][-1]['kind'], 'audio')
        self.assertEqual(read(protected)['status'], 'restricted')
