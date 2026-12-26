import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from video_folders import VideoFolders
from video_resolver import ResolveError
from workspace_server import WorkspaceServer


class VideoFolderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dir = self.root / "我的 视频"
        self.dir.mkdir()
        self.file = self.root / "prefs" / "video-folder.json"
        self.folders = VideoFolders(self.file)

    @patch("video_folders.choose_directory")
    def test_cancel_remember_change_and_stale_handles(self, picker):
        picker.side_effect = [None, self.dir, None, self.root]
        self.assertEqual(self.folders.choose(), {"cancelled": True})
        self.assertFalse(self.file.exists())
        first = self.folders.choose()["destination"]
        self.assertEqual(self.folders.destination(first["id"]), self.dir)
        self.folders.choose()
        self.assertEqual(self.folders.current(), first)
        restarted = VideoFolders(self.file)
        self.assertEqual(restarted.current()["path"], str(self.dir))
        self.assertNotEqual(restarted.current()["id"], first["id"])
        second = self.folders.choose(english=True)["destination"]
        picker.assert_called_with(self.dir, True)
        self.assertEqual(second["path"], str(self.root))
        with self.assertRaisesRegex(ResolveError, "folder_changed"):
            self.folders.destination(first["id"])

    @patch("video_folders.choose_directory")
    def test_missing_folder_does_not_recreate_or_fall_back(self, picker):
        picker.return_value = self.dir
        first = self.folders.choose()["destination"]
        self.dir.rmdir()
        self.assertIsNone(self.folders.current())
        self.assertIsNone(VideoFolders(self.file).current())
        with self.assertRaisesRegex(ResolveError, "folder_changed"):
            self.folders.destination(first["id"])
        self.assertFalse(self.dir.exists())

    @patch("video_folders.choose_directory")
    def test_picker_requires_auth_and_no_browser_paths(self, picker):
        server = WorkspaceServer(("127.0.0.1", 0), None, self.root / "report.html")
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"

        def send(action, data, origin=base):
            req = Request(base + "/api/video/" + action, data=json.dumps(data).encode(),
                          headers={"Origin": origin, "X-Workspace-Token": server.edit_token,
                                   "Content-Type": "application/json"})
            try:
                res = urlopen(req, timeout=3)
            except HTTPError as exc:
                res = exc
            with res:
                return res.code, json.loads(res.read().splitlines()[-1])

        self.assertEqual(send("folder", {"lang": "en"}, "https://example.org")[0], 403)
        self.assertEqual(send("folder", {"path": str(self.dir)})[0], 400)
        self.assertEqual(send("download", {"folder_id": str(self.dir), "source": "x"})[1]["error"], "folder_changed")
        picker.assert_not_called()
        picker.return_value = self.dir
        status, data = send("folder", {"lang": "zh-CN"})
        self.assertEqual(status, 200)
        self.assertEqual(send("resolve", {"sample": "flower"})[1]["destination"], data["destination"])
        self.assertNotIn(str(self.dir), data["destination"]["id"])
        self.assertEqual(list(self.dir.iterdir()), [])
