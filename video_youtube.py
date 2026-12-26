"""One user-selected guest download per request, through Yoink's public UI.

A provider selection is not a promise that the requested resolution exists.
Only publish a verified MP4 at the exact requested size. Never store provider
URLs, copy a browser profile, or forward share parameters.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import unicodedata
from pathlib import Path

from video_download import CATALOG_TTL, _container, _inspect, _publish, _run
from video_relay import SavedVideo
from video_resolver import ResolveError, YOUTUBE_ID

HELPER = Path(__file__).resolve().parent / "scripts/video/yoink.cjs"
QUALITIES = (1080, 720, 480)
MAX_OFFERS = 128
MAX_FILES = 48
MAX_BYTES = 1024 ** 3
DEADLINE = 960


def _matches(name, title, ident):
    if not isinstance(name, str) or len(name) > 512 or not re.fullmatch(r"[^/\\\x00-\x1f]+\.mp4", name, re.I):
        return False
    if ident in name:
        return True

    def letters(value):
        return "".join(c for c in unicodedata.normalize("NFKD", value).casefold() if c.isalnum())

    text = letters(title)
    return bool(text) and text[:32] in letters(name[:-4])


def _retrieve(directory, ident, quality, emit):
    """Use the ordinary website controls. Abort the browser on cancellation."""
    start = time.monotonic()
    try:
        child = subprocess.Popen(["node", str(HELPER), ident, str(quality)], cwd=directory,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError as exc:
        raise ResolveError("browser") from exc
    try:
        while True:
            try:
                raw, _ = child.communicate(timeout=1)
                break
            except subprocess.TimeoutExpired:
                pass
            elapsed = int(time.monotonic() - start)
            if elapsed >= DEADLINE:
                raise ResolveError("timeout")
            step, percent = "provider", 0
            try:
                token, value = (directory / "status").read_text("ascii").split()
                if token in {"requesting", "receiving"} and value.isdecimal():
                    step, percent = token, min(100, int(value))
            except (OSError, ValueError):
                pass
            if shutil.disk_usage(directory).free < 32 * 1024**2:
                raise ResolveError("disk")
            for part in (directory / "browser").glob("*"):
                try:
                    if part.stat().st_size > MAX_BYTES:
                        raise ResolveError("provider_limit")
                except FileNotFoundError:
                    pass
            emit({"stage": step, "elapsed": elapsed, "percent": percent})
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate()
    try:
        result = json.loads(raw) if child.returncode == 0 and len(raw) <= 8192 else None
    except (ValueError, UnicodeError):
        result = None
    if not isinstance(result, dict):
        raise ResolveError("browser")
    if result.get("ok") is not True or result.get("host") != "yoink.tools":
        error = result.get("error")
        if error == "oversize":
            raise ResolveError("provider_limit")
        safe = ("invalid", "timeout", "browser", "guest_check", "unexpected_file")
        raise ResolveError(error if error in safe else "provider")
    return result.get("name")


def _download(folder, ident, title, quality, emit):
    if not shutil.which("node") or not HELPER.exists():
        raise ResolveError("browser")
    if not shutil.which("ffprobe") or not shutil.which("ffmpeg"):
        raise ResolveError("tools")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    if folder.is_symlink() or shutil.disk_usage(folder).free < 64 * 1024**2:
        raise ResolveError("disk")
    with tempfile.TemporaryDirectory(prefix=".partial-", dir=folder) as temp:
        directory = Path(temp)
        emit({"stage": "provider"})
        name = _retrieve(directory, ident, quality, emit)
        if not _matches(name, title, ident):
            raise ResolveError("unexpected_file")
        emit({"stage": "verify"})
        file = directory / "source"
        if file.is_symlink() or not file.is_file():
            raise ResolveError("unexpected_file")
        size = file.stat().st_size
        if size > MAX_BYTES:
            raise ResolveError("provider_limit")
        if not size:
            raise ResolveError("invalid_file")
        with file.open("rb") as raw:
            if _container(raw.read(64)) != "mp4":
                raise ResolveError("unexpected_file")
        data = _inspect(file)
        if not data["video"] or not data["width"] or not data["height"]:
            raise ResolveError("invalid_file")
        actual = min(data["width"], data["height"])
        if actual != quality:
            return {"stage": "error", "error": "resolution_mismatch",
                    "requested": quality, "actual": actual}
        # A correct MP4 header alone does not prove that the file is complete.
        _run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "3",
              "-protocol_whitelist", "file", "-format_whitelist", "mov", "-i", str(file),
              "-map", "0:v:0", "-map", "0:a:0?", "-f", "null", "-"], timeout=900)
        label = f'{data["width"]}x{data["height"]}' + ("" if data["audio"] else "-silent")
        emit({"stage": "publishing"})
        target = _publish(file, folder, f"youtube-{ident}-yoink-{label}", "mp4")
        return {**data, "stage": "saved", "provider": "yoink", "quality": quality,
                "file": target.name, "path": str(target), "size": size}


class YouTubeDownloads:
    """Only an existing, recent resolution can start a third-party request."""

    def __init__(self, relay):
        self.relay = relay
        self.lock = threading.Lock()
        self.offers = {}
        self.saved = {}
        self.running = set()

    def expire(self):
        with self.lock:
            now = time.monotonic()
            for table in self.offers, self.saved:
                while table and table[next(iter(table))][0] <= now:
                    del table[next(iter(table))]

    @staticmethod
    def _insert(table, key, value, limit):
        table.pop(key, None)
        table[key] = (time.monotonic() + CATALOG_TTL, *value)
        if len(table) > limit:
            del table[next(iter(table))]

    def _links(self, saved):
        results = []
        for entry in saved:
            if not entry or entry[0] <= time.monotonic():
                continue
            _, media, info = entry
            try:
                with media.open():
                    results.append({**info, "local": self.relay.issue_saved(media)["path"]})
            except ResolveError:
                continue
        return results

    def attach(self, info):
        ident = info.get("id")
        if (info.get("platform") != "youtube" or info.get("sources") or
                info.get("status") not in {"guest_check", "no_media"} or not info.get("metadata_available") or
                not isinstance(ident, str) or not YOUTUBE_ID.fullmatch(ident) or not info.get("title")):
            return
        key = secrets.token_urlsafe(24)
        with self.lock:
            self._insert(self.offers, key, (ident, info["title"]), MAX_OFFERS)
            previous = [self.saved.get((ident, quality)) for quality in QUALITIES]
        info["provider"] = {"name": "yoink", "offer": key, "saved": self._links(previous)}

    def download(self, request, catalog, emit, *, folder=None):
        if (not isinstance(request, dict) or set(request) != {"provider", "offer", "quality"} or
                request["provider"] != "yoink" or not isinstance(request["offer"], str) or
                type(request["quality"]) is not int or request["quality"] not in QUALITIES):
            raise ResolveError("invalid")
        quality = request["quality"]
        with self.lock:
            offer = self.offers.get(request["offer"])
            if not offer or offer[0] <= time.monotonic():
                raise ResolveError("expired")
            _, ident, title = offer
            key = (ident, quality)
            if key in self.running or not catalog.slots.acquire(blocking=False):
                raise ResolveError("busy")
            self.running.add(key)
            previous = self.saved.get(key)
        try:
            existing = self._links([previous])
            folder = folder or catalog.folder
            if existing and Path(existing[0]["path"]).parent == folder:
                return existing[0]
            data = _download(folder, ident, title, quality, emit)
            if data["stage"] != "saved":
                return data
            media = SavedVideo.capture(Path(data["path"]))
            with self.lock:
                self._insert(self.saved, key, (media, data), MAX_FILES)
            return {**data, "local": self.relay.issue_saved(media)["path"]}
        finally:
            with self.lock:
                self.running.discard(key)
            catalog.slots.release()
