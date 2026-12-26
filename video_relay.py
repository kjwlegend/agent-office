"""Short-lived, same-origin media handles and a single HTTP byte-range relay."""

from __future__ import annotations

import http.client
import os
import re
import secrets
import stat
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from video_resolver import RELAY_SAMPLE, ResolveError, authorized_media, open_media

STREAM_PATH = "/api/video/stream/"
TTL = 15 * 60
MAX_HANDLES = 64
RANGE = re.compile(r"bytes=(?:[0-9]{1,18}-[0-9]{0,18}|-[0-9]{1,18})")
CONTENT_RANGE = re.compile(r"bytes ([0-9]{1,18})-([0-9]{1,18})/([0-9]{1,18}|\*)")
MEDIA_TYPES = {
    "video/mp4", "video/webm", "video/quicktime", "video/ogg", "video/x-m4v",
    "audio/mp4", "audio/mpeg", "audio/webm", "audio/ogg", "audio/aac",
    "application/octet-stream",
}


@dataclass(frozen=True)
class SavedVideo:
    """An immutable reference to one MP4 that this process has just published."""
    path: Path
    identity: tuple

    @staticmethod
    def _identity(info):
        if not stat.S_ISREG(info.st_mode):
            raise ResolveError("expired")
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns

    @classmethod
    def capture(cls, path):
        if path.suffix != ".mp4":
            raise ResolveError("invalid_file")
        return cls(path, cls._identity(path.lstat()))

    def open(self):
        try:
            descriptor = os.open(self.path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                                 | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
            try:
                if self._identity(os.fstat(descriptor)) != self.identity:
                    raise ResolveError("expired")
                return os.fdopen(descriptor, "rb")
            except BaseException:
                os.close(descriptor)
                raise
        except OSError as exc:
            raise ResolveError("expired") from exc


class VideoRelay:
    """Keep CDN query strings out of HTTP paths, logs and persistent storage."""

    def __init__(self):
        self.lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(4)
        self.sessions = {}

    def expire(self):
        now = time.monotonic()
        with self.lock:
            while self.sessions:
                key = next(iter(self.sessions))
                if self.sessions[key][0] > now:
                    break
                del self.sessions[key]

    def issue(self, data, secret):
        if data == {"sample": "flower"}:
            target = ("sample", RELAY_SAMPLE)
        else:
            target = authorized_media(data, secret)
        return self.issue_target(*target)

    def issue_target(self, name, url, origin="", kind=""):
        # Bilibili often labels MP4 tracks as generic binary downloads.
        mp4_type = ""
        if name == "bilibili" and urlsplit(url).path.lower().endswith((".m4s", ".mp4", ".m4a")):
            mp4_type = {"silent": "video/mp4", "video": "video/mp4", "audio": "audio/mp4"}.get(kind, "")
        return self._issue((name, url, origin, mp4_type))

    def issue_saved(self, media):
        if not isinstance(media, SavedVideo):
            raise ResolveError("invalid")
        return self._issue(media)

    def _issue(self, target):
        path = STREAM_PATH + secrets.token_urlsafe(24)
        with self.lock:
            if len(self.sessions) >= MAX_HANDLES:
                del self.sessions[next(iter(self.sessions))]
            self.sessions[path] = (time.monotonic() + TTL, target)
        return {"path": path}

    def serve(self, handler):
        # A handle is private to a loopback client. No forwarding of cookies,
        # caller-supplied URLs, Authorization, Origin or other browser headers.
        origin = "http://" + handler.headers["Host"]
        # "none" is used for a URL pasted into the address bar. External
        # web pages still cannot load a copied playback link.
        if (handler.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none") or
                handler.headers.get("Origin", origin) != origin):
            return handler.respond(403, b"")
        with self.lock:
            expiry, target = self.sessions.get(handler.path, (0, None))
        if not target or expiry <= time.monotonic():
            return handler.respond(410, b"")
        ranges = handler.headers.get_all("Range", [])
        if len(ranges) > 1 or (ranges and not RANGE.fullmatch(ranges[0])):
            return handler.respond(416, b"")
        if ranges:
            start, end = ranges[0][6:].split("-")
            if (not start and not int(end)) or (start and end and int(start) > int(end)):
                return handler.respond(416, b"")
        if not self.slots.acquire(blocking=False):
            return handler.respond(429, b"")
        try:
            if isinstance(target, SavedVideo):
                return self._local(handler, target, ranges)
            name, url, origin, mp4_type = target
            with open_media(name, url, handler.headers.get("Range"), handler.command, origin=origin) as (_, _, upstream):
                self._forward(handler, upstream, mp4_type)
        except (ResolveError, OSError, http.client.HTTPException, ValueError):
            handler.respond(502, b"")
        finally:
            self.slots.release()

    @staticmethod
    def _local(handler, target, ranges):
        try:
            source = target.open()
        except ResolveError:
            return handler.respond(410, b"")
        with source:
            total = os.fstat(source.fileno()).st_size
            start, end = 0, total - 1
            if ranges:
                first, last = ranges[0][6:].split("-")
                start = int(first) if first else max(0, total - int(last))
                if first and last:
                    end = min(end, int(last))
                if start > end:
                    return handler.respond(416, b"", extra_headers={"Content-Range": f"bytes */{total}"})
            remaining = end - start + 1
            source.seek(start)
            handler.send_response(206 if ranges else 200)
            handler._send_security_headers()
            handler.send_header("Cross-Origin-Resource-Policy", "same-origin")
            handler.send_header("Content-Security-Policy", "default-src 'none'; media-src 'self'; frame-ancestors 'none'; sandbox allow-same-origin")
            handler.send_header("Content-Type", "video/mp4")
            handler.send_header("Content-Length", str(remaining))
            handler.send_header("Accept-Ranges", "bytes")
            if ranges:
                handler.send_header("Content-Range", f"bytes {start}-{end}/{total}")
            handler.end_headers()
            if handler.command == "HEAD":
                return
            try:
                while remaining:
                    block = source.read(min(remaining, 65536))
                    if not block:
                        return
                    handler.wfile.write(block)
                    remaining -= len(block)
            except OSError:
                return

    @staticmethod
    def _forward(handler, upstream, mp4_type=""):
        # Only relay binary media and validated size/range headers. In
        # particular, do not serve an upstream HTML sign-in page as localhost.
        headers = upstream.headers
        status = upstream.code
        if status not in (200, 206):
            extra = {}
            if status == 416 and re.fullmatch(r"bytes \*/[0-9]{1,18}", headers.get("Content-Range", "")):
                extra["Content-Range"] = headers["Content-Range"]
            return handler.respond(status if status in (401, 403, 404, 410, 416, 429) else 502, b"", extra_headers=extra)
        mime = headers.get_content_type()
        if mime not in MEDIA_TYPES or headers.get("Content-Encoding", "identity").lower() != "identity":
            return handler.respond(415, b"")
        if mime == "application/octet-stream" and mp4_type:
            mime = mp4_type
        length = headers.get("Content-Length")
        if length is not None and not re.fullmatch(r"[0-9]{1,18}", length):
            return handler.respond(502, b"")
        size = int(length) if length is not None else None
        if status == 206:
            match = CONTENT_RANGE.fullmatch(headers.get("Content-Range", ""))
            if not match or not handler.headers.get("Range"):
                return handler.respond(502, b"")
            first, last = int(match[1]), int(match[2])
            start, end = handler.headers["Range"][6:].split("-")
            total = int(match[3]) if match[3] != "*" else None
            if (last < first or (total is not None and total <= last) or
                    (start and (first != int(start) or (end and last > int(end)))) or
                    (not start and total is not None and (last != total - 1 or first != max(0, total - int(end)))) or
                    (size is not None and size != last - first + 1)):
                return handler.respond(502, b"")
            size = last - first + 1
        handler.send_response(status)
        handler._send_security_headers()
        handler.send_header("Cross-Origin-Resource-Policy", "same-origin")
        handler.send_header("Content-Security-Policy", "default-src 'none'; media-src 'self'; frame-ancestors 'none'; sandbox allow-same-origin")
        handler.send_header("Content-Type", mime)
        if status == 206:
            handler.send_header("Content-Range", match[0])
        if status == 206 or headers.get("Accept-Ranges") == "bytes":
            handler.send_header("Accept-Ranges", "bytes")
        if size is not None:
            handler.send_header("Content-Length", str(size))
        handler.close_connection = True
        handler.end_headers()
        if handler.command == "HEAD":
            return
        try:
            while size is None or size > 0:
                chunk = upstream.read(min(size, 65536) if size is not None else 65536)
                if not chunk:
                    break
                handler.wfile.write(chunk)
                if size is not None:
                    size -= len(chunk)
        except (OSError, http.client.HTTPException):
            # Headers were sent. A seek or cancellation closes this stream.
            return
