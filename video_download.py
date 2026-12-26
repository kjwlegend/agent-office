"""Check and save only media offered for the selected post in this workbench."""

from __future__ import annotations

import http.client
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from video_relay import CONTENT_RANGE, MEDIA_TYPES
from video_resolver import RELAY_SAMPLE, ResolveError, _media_url, open_media

CATALOG_TTL = 1800
MAX_ENTRIES = 1024
BUFFER_SIZE = 256 * 1024
SAMPLE = {"platform": "sample", "id": "flower", "title": "MDN · Flower", "status": "resolved",
          "page_url": "https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/video",
          "sources": [{"kind": "video", "url": RELAY_SAMPLE, "width": 960, "height": 540, "codec": "H.264"}]}


@dataclass(frozen=True)
class Source:
    group: str
    platform: str
    stem: str
    url: str
    origin: str
    kind: str
    expires: float
    width: int = 0
    height: int = 0

    def open(self, byte_range):
        return open_media(self.platform, self.url, byte_range, origin=self.origin)

    def check_dimensions(self, media):
        if self.platform not in ("youtube", "commons") or self.kind not in ("video", "silent"):
            return
        if ((self.width and media["width"] != self.width) or
                (self.height and media["height"] != self.height)):
            raise ResolveError("resolution_mismatch")


def _container(prefix):
    if prefix[4:8] in (b"ftyp", b"styp"):
        return "mp4"
    if prefix.startswith(b"\x1aE\xdf\xa3"):
        return "webm"
    if prefix.startswith(b"OggS"):
        return "ogg"
    if prefix.startswith(b"ID3") or prefix.startswith((b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
        return "mp3"
    raise ResolveError("not_media")


def _response_size(response, start=0):
    headers = response.headers
    if response.code not in (200, 206):
        raise ResolveError({401: "login", 403: "denied", 404: "missing", 410: "expired",
                            429: "limited"}.get(response.code, "upstream"))
    if headers.get_content_type() not in MEDIA_TYPES or headers.get("Content-Encoding", "identity") != "identity":
        raise ResolveError("not_media")
    size = headers.get("Content-Length")
    if size is not None and not re.fullmatch(r"[0-9]{1,18}", size):
        raise ResolveError("incomplete")
    size = int(size) if size is not None else None
    if response.code == 200:
        if start:
            raise ResolveError("incomplete")
        return size, size
    match = CONTENT_RANGE.fullmatch(headers.get("Content-Range", ""))
    if not match or match[3] == "*" or int(match[1]) != start:
        raise ResolveError("incomplete")
    end, total = int(match[2]), int(match[3])
    if end < start or end >= total or (size is not None and size != end + 1 - start):
        raise ResolveError("incomplete")
    return total, end + 1


def inspect_source(source):
    # Commons can list a completed older transcode without pixel dimensions.
    # Read just enough WebM data for its track headers, never the full video.
    probe_size = 8192 if source.platform == "commons" else 96
    with source.open(f"bytes=0-{probe_size - 1}") as (url, hops, response):
        report = {"url": url, "http": response.code, "hops": hops, "ok": False}
        try:
            total, _ = _response_size(response)
            block = response.read(probe_size)
            container = _container(block)
            if source.platform == "commons":
                if container != "webm":
                    raise ResolveError("not_media")
                try:
                    report["media"] = _inspect(None, prefix=block)
                except ResolveError:
                    # Some headers extend beyond the bounded initial range.
                    # Saving always runs a separate check of the complete file.
                    pass
                if report.get("media"):
                    source.check_dimensions(report["media"])
            return {**report, "ok": True, "size": total, "container": container, "via_origin": bool(source.origin),
                    "type": response.headers.get_content_type()}
        except ResolveError as exc:
            return {**report, "error": str(exc)}


def _receive(source, dest, update):
    offset, total, started = 0, None, time.monotonic()
    check_space = 0
    with dest.open("xb") as output:
        # Some CDNs cap the response to an initial range. Continue exactly at
        # the next byte and fail closed on gaps or a changed object size.
        while True:
            with source.open(f"bytes={offset}-") as (_, _, response):
                length, stop = _response_size(response, offset)
                if offset and length != total:
                    raise ResolveError("incomplete")
                total = length
                if total and shutil.disk_usage(dest.parent).free < total - offset + 16 * 1024**2:
                    raise ResolveError("disk")
                while stop is None or offset < stop:
                    if time.monotonic() - started > 7200:
                        raise ResolveError("timeout")
                    if total is None and offset >= check_space:
                        if shutil.disk_usage(dest.parent).free < 24 * 1024**2:
                            raise ResolveError("disk")
                        check_space = offset + 8 * 1024**2
                    block = response.read(min(BUFFER_SIZE, stop-offset) if stop is not None else BUFFER_SIZE)
                    if not block:
                        break
                    if not offset:
                        _container(block[:96])
                    output.write(block)
                    offset += len(block)
                    update(offset, total)
            if not offset or (stop is not None and stop != offset):
                raise ResolveError("incomplete")
            if total is None or offset == total:
                return


def _run(args, timeout=45, *, prefix=None):
    try:
        proc = subprocess.run(args, stdin=subprocess.DEVNULL if prefix is None else None, input=prefix, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=timeout, check=False)
    except FileNotFoundError as exc:
        raise ResolveError("tools") from exc
    except subprocess.TimeoutExpired as exc:
        raise ResolveError("timeout") from exc
    if proc.returncode:
        raise ResolveError("invalid_file")
    return proc.stdout


# FFmpeg handles only local binary files. Playlists, network inputs, and
# external references are not accepted.
_INPUT = ["-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,webm,ogg,mp3"]


def _inspect(path, *, prefix=None):
    args = _INPUT if prefix is None else ["-protocol_whitelist", "pipe", "-format_whitelist", "matroska,webm"]
    raw = _run(["ffprobe", "-v", "error", *args, "-show_entries",
                "format=duration,format_name:stream=codec_type,codec_name,width,height,duration",
                "-of", "json", str(path) if prefix is None else "pipe:0"],
               timeout=45 if prefix is None else 5, prefix=prefix)
    try:
        result = json.loads(raw)
        video = next((s for s in result["streams"] if s.get("codec_type") == "video"), {})
        audio = next((s for s in result["streams"] if s.get("codec_type") == "audio"), {})
        duration = float(result["format"].get("duration") or video.get("duration") or audio.get("duration") or 0)
        if not (0 < duration < 1e10) or not (video or audio):
            raise ValueError()
        return {"duration": round(duration, 3), "width": video.get("width", 0), "height": video.get("height", 0),
                "video": video.get("codec_name", ""), "audio": audio.get("codec_name", "")}
    except (KeyError, TypeError, ValueError) as exc:
        raise ResolveError("invalid_file") from exc


def _extension(path, info):
    with path.open("rb") as data:
        fmt = _container(data.read(96))
    if fmt == "mp4" and not info["video"]:
        return "m4a"
    return fmt


def _publish(path, folder, name, ext):
    # Hard-link within a single volume, so a partial file is never visible
    # under the final name and a second download never replaces an earlier one.
    path.chmod(0o600)
    for i in range(1, 10001):
        dest = folder / (name + ("" if i == 1 else f" ({i})") + "." + ext)
        try:
            os.link(path, dest)
            return dest
        except FileExistsError:
            continue
    raise ResolveError("disk")


def _convert_mp4(path, info):
    target = path.with_name("converted.mp4")
    try:
        _run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "3", *_INPUT, "-i", str(path),
              "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1",
              "-c:v", "libx264", "-threads", "3", "-preset", "faster", "-crf", "18", "-pix_fmt", "yuv420p",
              "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(target)], timeout=1800)
        checked = _inspect(target)
    except ResolveError as exc:
        if str(exc) == "invalid_file":
            raise ResolveError("convert_failed") from exc
        raise
    if (checked["video"] != "h264" or (info["audio"] and checked["audio"] != "aac")
            or abs(checked["duration"] - info["duration"]) > 1
            or any(checked[key] != info[key] for key in ("width", "height"))):
        raise ResolveError("convert_failed")
    return target, checked


def save_media(source, audio, folder, emit, *, convert=False):
    if source.kind not in ("video", "audio", "silent"):
        raise ResolveError("not_media")
    if audio and (source.kind != "silent" or source.group != audio.group or audio.kind != "audio"):
        raise ResolveError("invalid")
    if convert and (source.platform != "commons" or source.kind != "video" or audio):
        raise ResolveError("invalid")
    if not shutil.which("ffprobe") or ((audio or convert) and not shutil.which("ffmpeg")):
        raise ResolveError("tools")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    if folder.is_symlink():
        raise ResolveError("disk")
    with tempfile.TemporaryDirectory(prefix=".partial-", dir=folder) as tmp:
        path = Path(tmp) / "source"
        second = Path(tmp) / "audio"
        for item, target in [(source, path), (audio, second)]:
            if not item:
                continue
            last = 0
            def update(done, total):
                nonlocal last
                now = time.monotonic()
                if now-last > .3 or done == total:
                    emit({"stage": "audio" if item.kind == "audio" else "video", "done": done, "total": total})
                    last = now
            _receive(item, target, update)
        emit({"stage": "verify"})
        info = _inspect(path)
        if not info["audio" if source.kind == "audio" else "video"]:
            raise ResolveError("invalid_file")
        source.check_dimensions(info)
        ext = _extension(path, info)
        if convert:
            if ext != "webm":
                raise ResolveError("invalid_file")
            emit({"stage": "convert"})
            path, info = _convert_mp4(path, info)
            ext = "mp4"
        if audio:
            sound = _inspect(second)
            if not sound["audio"] or abs(info["duration"] - sound["duration"]) > max(2, info["duration"]*.005):
                raise ResolveError("mismatch")
            emit({"stage": "merge"})
            ext = "mp4" if ext == "mp4" and sound["audio"] in {"aac", "mp3", "alac"} else "mkv"
            merged = Path(tmp) / ("joined." + ext)
            _run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", *_INPUT, "-i", str(path),
                  *_INPUT, "-i", str(second), "-map", "0:v:0", "-map", "1:a:0",
                  "-map_metadata", "-1", "-c", "copy", str(merged)], timeout=900)
            path, info = merged, _inspect(merged)
            if not info["video"] or not info["audio"]:
                raise ResolveError("invalid_file")
        label = f'{info["width"]}x{info["height"]}' if info["video"] else "audio"
        if info["video"] and not info["audio"]:
            label += "-silent"
        emit({"stage": "publishing"})
        dest = _publish(path, folder, source.stem + "-" + label, ext)
        return {**info, "file": dest.name, "path": str(dest), "size": dest.stat().st_size, "stage": "saved"}


class VideoCatalog:
    """The browser picks an existing source ID, never a filesystem destination."""

    def __init__(self, folder=None):
        self.folder = folder or Path.home() / "Downloads" / "Codex Office"
        self.lock = threading.Lock()
        self.entries = {}
        self.slots = threading.BoundedSemaphore(2)

    def expire(self):
        with self.lock:
            now = time.monotonic()
            while self.entries:
                first = next(iter(self.entries))
                if self.entries[first].expires > now:
                    break
                del self.entries[first]

    def register(self, result):
        name = result["platform"]
        group = secrets.token_urlsafe(16)
        origin = result.pop("_origin", "") or ("https://" + urlsplit(result["page_url"]).hostname + "/"
                                               if name in ("bilibili", "douyin", "tiktok", "xiaohongshu") else "")
        stem = name + "-" + re.sub(r"[^A-Za-z0-9_-]", "", result.get("id", ""))[:70]
        if result.get("cid"):
            stem += "-" + str(result["cid"])
        with self.lock:
            for track in result["sources"]:
                key = secrets.token_urlsafe(24)
                self.entries[key] = Source(group, name, stem, _media_url(name, track["url"]), origin,
                                           track["kind"], time.monotonic()+CATALOG_TTL,
                                           track.get("width", 0), track.get("height", 0))
                track["source"] = key
                if len(self.entries) > MAX_ENTRIES:
                    del self.entries[next(iter(self.entries))]
        return result

    def get(self, key):
        if not isinstance(key, str):
            raise ResolveError("invalid")
        with self.lock:
            source = self.entries.get(key)
        if not source or source.expires <= time.monotonic():
            raise ResolveError("expired")
        return source

    def download(self, params, emit, *, folder=None):
        if (not isinstance(params, dict) or set(params) not in ({"source"}, {"source", "audio"}, {"source", "convert"})
                or ("convert" in params and params["convert"] != "mp4")):
            raise ResolveError("invalid")
        source = self.get(params["source"])
        audio = self.get(params["audio"]) if "audio" in params else None
        if not self.slots.acquire(blocking=False):
            raise ResolveError("busy")
        try:
            return save_media(source, audio, folder or self.folder, emit, convert="convert" in params)
        except http.client.HTTPException as exc:
            raise ResolveError("incomplete") from exc
        finally:
            self.slots.release()
