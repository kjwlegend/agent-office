"""Opt-in, ID-matched lookup of openly licensed video files on Wikimedia Commons.

The file comes from Wikimedia. Never treat it as a YouTube CDN stream, or combine
it with tracks from YouTube or another file page.
"""

from __future__ import annotations

import re
import time
from html.parser import HTMLParser
from urllib.parse import urlencode

from video_resolver import (
    COMMONS_AGENT, YOUTUBE_ID, ResolveError, _Result, _get, _identifier,
    _json, _list, _media_url, _obj, _read_page, _split,
)


class _Metadata(HTMLParser):
    """Extract only text and explicit YouTube links from a credit field."""

    def __init__(self, value):
        super().__init__()
        self.parts = []
        self.ids = set()
        if isinstance(value, str):
            self.feed(value[:8192])
            self.close()
        self.text = " ".join("".join(self.parts).split())[:180]

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href") or ""
        if tag != "a" or not href:
            return
        if href.startswith("//"):
            href = "https:" + href
        try:
            _split(href)
            ident = _identifier("youtube", href)
        except ResolveError:
            return
        if ident:
            self.ids.add(ident)


def _license(meta):
    code = str(_get(meta, "License", "value") or "").lower()
    if code == "pd" and _get(meta, "LicenseShortName", "value") == "Public domain":
        return "Public domain", ""
    if code in ("cc-zero", "cc0"):
        return "CC0", "https://creativecommons.org/publicdomain/zero/1.0/"
    match = re.fullmatch(r"cc-(by(?:-sa)?)-([1-4]\.0|2\.5)", code)
    if not match:
        return None
    path = f"creativecommons.org/licenses/{match[1]}/{match[2]}"
    if str(_get(meta, "LicenseUrl", "value") or "").rstrip("/") not in ("https://" + path, "http://" + path):
        return None
    return f"CC {match[1].upper()} {match[2]}", "https://" + path + "/"


def _file(ident, page):
    if _get(page, "ns") != 6 or page.get("imagerepository") != "local":
        return None
    info = _obj((_list(page.get("videoinfo")) or [{}])[0])
    meta = _obj(info.get("extmetadata"))
    if not str(info.get("mime") or "").startswith("video/") or _get(meta, "Restrictions", "value"):
        return None
    credit = _Metadata(_get(meta, "Credit", "value"))
    if credit.ids != {ident}:
        return None
    license_info = _license(meta)
    artist = _Metadata(_get(meta, "Attribution", "value") or _get(meta, "Artist", "value")).text
    if not license_info or not artist:
        return None
    page_url = info.get("descriptionurl")
    try:
        parts = _split(page_url)
    except ResolveError:
        return None
    if (parts.scheme != "https" or parts.hostname != "commons.wikimedia.org"
            or not parts.path.startswith("/wiki/File:") or parts.query):
        return None

    result = _Result("commons", page_url, ident=ident)
    result.title = _Metadata(_get(meta, "ObjectName", "value")).text or str(page.get("title", ""))[5:185]
    # Only use VP9 WebM versions of this exact Wikimedia file. A historical
    # transcode may still be offered in transcodestatus but omitted from the
    # short player list. Require a completed record and the same URL prefix.
    versions = {}
    prefix = None
    for item in _list(info.get("derivatives")):
        key = str(_get(item, "transcodekey") or "")
        if not re.fullmatch(r"[1-9]\d{2,3}p\.vp9\.webm", key):
            continue
        try:
            url = _media_url("commons", item.get("src"))
        except ResolveError:
            continue
        if not url.endswith("." + key):
            continue
        base = url[:-len(key)]
        if prefix and prefix != base:
            return None
        prefix = base
        versions[key] = item
    if not prefix:
        return None
    for key, status in _obj(page.get("transcodestatus")).items():
        if (re.fullmatch(r"[1-9]\d{2,3}p\.vp9\.webm", key) and _get(status, "time_success")
                and not _get(status, "error") and str(_get(status, "state")) == "4"):
            versions.setdefault(key, {})
    for key, item in versions.items():
        status = _obj(_get(page, "transcodestatus", key))
        if status.get("error"):
            continue
        result.add(prefix + key, codec="VP9", width=item.get("width"), height=item.get("height"),
                   bitrate=item.get("bandwidth") or status.get("final_bitrate"),
                   size=status.get("size"), label=key.split(".")[0])
    if not result.tracks:
        return None
    return {**result.response(), "credit": {
        "author": artist, "license": license_info[0], "license_url": license_info[1],
        "youtube_url": "https://www.youtube.com/watch?v=" + ident,
        "silent": "Videos without audio" in str(_get(meta, "Categories", "value")).split("|"),
    }}


def public_copy(ident):
    """Look for links in the File namespace, then verify the actual source field."""
    if not isinstance(ident, str) or not YOUTUBE_ID.fullmatch(ident):
        raise ResolveError("invalid")
    deadline = time.monotonic() + 30
    for base in ("www.youtube.com/watch?v=", "youtu.be/"):
        query = urlencode({"action": "query", "format": "json", "formatversion": 2,
                           "generator": "exturlusage", "geunamespace": 6,
                           "geuquery": base + ident, "geulimit": 8,
                           "prop": "videoinfo|transcodestatus",
                           "viprop": "url|mime|size|derivatives|extmetadata"})
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ResolveError("timeout")
        dest, body = _read_page("https://commons.wikimedia.org/w/api.php?" + query,
                                min(remaining, 18), user_agent=COMMONS_AGENT)
        data = _obj(_json(body))
        if dest is not None or not data.get("batchcomplete") or data.get("error"):
            raise ResolveError("upstream")
        matches = [file for page in _list(_get(data, "query", "pages")) if (file := _file(ident, page))]
        if matches:
            def rank(file):
                labels = {s["label"] for s in file["sources"]}
                return len(labels & {"480p", "720p", "1080p"}), len(labels)
            return max(matches, key=rank)
    raise ResolveError("no_copy")
