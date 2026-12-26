"""Inspect public video pages and open selected media without browser credentials."""

from __future__ import annotations

import base64
import gzip
import hmac
import http.client
import json
import re
import subprocess
import time
import zlib
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, unquote, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from app_version import REPOSITORY_URL, VERSION

# Only contact named first-party page hosts, including on every redirect.
PAGES = {
    "douyin": ("douyin.com", "www.douyin.com", "v.douyin.com", "www.iesdouyin.com", "iesdouyin.com"),
    "bilibili": ("bilibili.com", "www.bilibili.com", "m.bilibili.com", "b23.tv", "bili2233.cn"),
    "youtube": ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "www.youtube-nocookie.com"),
    "wechat": ("weixin.qq.com", "channels.weixin.qq.com"),
    "xiaohongshu": ("www.xiaohongshu.com", "xiaohongshu.com", "xhslink.com", "www.xhslink.com", "xhslink.cn"),
    "tiktok": ("tiktok.com", "www.tiktok.com", "m.tiktok.com", "vt.tiktok.com", "vm.tiktok.com"),
}
PLATFORM = {domain: name for name, domains in PAGES.items() for domain in domains}
# Both the probe and the optional streaming relay enforce this list on every hop.
RELAY_SAMPLE = "https://developer.mozilla.org/shared-assets/videos/flower.mp4"
MEDIA = {
    "douyin": ("douyinvod.com", "douyin.com", "douyinpic.com", "snssdk.com", "bytecdn.cn",
               "byteimg.com", "amemv.com", "pstatp.com", "ixigua.com"),
    "bilibili": ("bilivideo.com", "bilivideo.cn", "bilivideo.net", "bilibili.com", "biliapi.net"),
    "youtube": ("googlevideo.com",),
    "wechat": ("video.qq.com", "finder.video.qq.com", "wxqcloud.qq.com", "wx.qlogo.cn",
               "wechatvideo.com", "wxv.qq.com", "wxapp.tc.qq.com", "weixin.qq.com"),
    "xiaohongshu": ("xhscdn.com", "xiaohongshu.com", "xhscdn.net", "xhs.cn"),
    "tiktok": ("tiktok.com", "tiktokcdn.com", "tiktokcdn-us.com", "tiktokcdn-eu.com",
               "tiktokv.com", "tiktokv.us", "tiktokcdn-in.com", "byteoversea.com", "ttwstatic.com"),
}
MAX_PAGE = 5 * 1024 * 1024
MAX_HOPS = 6
MAX_SOURCES = 64
COMMONS_AGENT = f"AgentOffice/{VERSION} ({REPOSITORY_URL}; public video source lookup)"
YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_LINK = re.compile(r"""https?://[^\s<>"'，。！？、（）【】《》「」“”]+""", re.I)
_HOST = re.compile(r"[a-z0-9.-]+", re.ASCII)


class ResolveError(Exception):
    """A safe status code, without the input URL, cookies or provider response."""


class _NoRedirect(HTTPRedirectHandler):
    def http_error_302(self, req, fp, code, msg, headers):
        return fp

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def _split(value):
    if not isinstance(value, str) or len(value) > 16384 or re.search(r'[\x00-\x20\x7f\\]', value):
        raise ResolveError("invalid")
    try:
        part = urlsplit(value)
        if (part.scheme not in ("https", "http") or not part.hostname or
                not _HOST.fullmatch(part.hostname) or part.netloc.lower() != part.hostname):
            raise ResolveError("invalid")
        return part
    except ValueError as exc:
        raise ResolveError("invalid") from exc


def _page(value, expected=None):
    parts = _split(value)
    name = PLATFORM.get(parts.hostname)
    if not name or (expected and name != expected):
        raise ResolveError("redirect" if expected else "unsupported")
    if name == "douyin":
        modal = (parse_qs(parts.query).get("modal_id") or [""])[0]
        if re.fullmatch(r"[0-9]{5,25}", modal):
            return name, "https://www.douyin.com/video/" + modal
    path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
    query = quote(parts.query, safe="/%?:@!$&'()*+,;=-._~")
    return name, urlunsplit(("https", parts.hostname, path, query, ""))


def _media_url(name, url):
    if name == "sample" and url == RELAY_SAMPLE:
        return url
    if isinstance(url, str) and url.startswith("//"):
        url = "https:" + url
    parts = _split(url)
    if name == "commons":
        if (parts.scheme != "https" or parts.hostname != "upload.wikimedia.org" or parts.query
                or not re.fullmatch(r"/wikipedia/commons/transcoded/[a-f0-9]/[a-f0-9]{2}/([^/]+)/\1\.\d{3,4}p\.vp9\.webm", parts.path)
                or unquote(parts.path.split("/")[-2]) in (".", "..")
                or re.search(r"[/\\\x00-\x1f]", unquote(parts.path.split("/")[-2]))):
            raise ResolveError("redirect")
        return urlunsplit(("https", parts.hostname, parts.path, "", ""))
    # Douyin also publishes video/tos objects on its dy-specific CDN hosts.
    # Do not admit arbitrary subdomains, paths or third-party relay services.
    douyin_cdn = (name == "douyin" and re.fullmatch(r"v[0-9]+-dy-[a-z0-9-]+\.zjcdn\.com", parts.hostname)
                  and "/video/tos/" in parts.path)
    if not douyin_cdn and not any(parts.hostname == d or parts.hostname.endswith("." + d) for d in MEDIA.get(name, ())):
        raise ResolveError("redirect")
    if parts.path.lower().endswith((".html", ".jpg", ".jpeg", ".webp", ".png", ".gif")):
        raise ResolveError("not_media")
    return urlunsplit(("https", parts.hostname, parts.path, parts.query, ""))


def probe_ticket(secret, name, url):
    # Authorize only the precise candidates issued by this running workbench.
    return hmac.digest(secret, (name + "\n" + url).encode(), "sha256").hex()


def authorized_media(data, secret):
    if (not isinstance(data, dict) or set(data) != {"platform", "url", "ticket"}
            or not all(isinstance(v, str) for v in data.values())):
        raise ResolveError("invalid")
    name, url = data["platform"], data["url"]
    if (name not in MEDIA or not data["ticket"].isascii() or
            not hmac.compare_digest(probe_ticket(secret, name, url), data["ticket"])):
        raise ResolveError("invalid")
    return name, _media_url(name, url)


@contextmanager
def open_media(name, url, byte_range=None, method="GET", *, origin=""):
    """Follow only provider redirects. Close upstream even on a cancelled seek."""
    deadline = time.monotonic() + 15
    opener = build_opener(_NoRedirect())
    for hop in range(MAX_HOPS + 1):
        url = _media_url(name, url)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ResolveError("timeout")
        headers = {"User-Agent": COMMONS_AGENT if name == "commons" else f"AgentOffice/{VERSION}",
                   "Accept-Encoding": "identity"}
        # Match the public document that supplied this link, without forwarding
        # the share URL, its query, cookies or caller-controlled headers.
        if origin:
            if origin not in {"https://" + host + "/" for host in PAGES.get(name, ())} and not (
                    name == "douyin" and origin == "https://open.douyin.com/"):
                raise ResolveError("invalid")
            headers["Referer"] = origin
        if byte_range:
            headers["Range"] = byte_range
        request = Request(url, headers=headers, method=method)
        try:
            response = opener.open(request, timeout=min(remaining, 12))
        except HTTPError as exc:
            response = exc
        except (OSError, http.client.HTTPException, ValueError) as exc:
            raise ResolveError("network") from exc
        with response:
            if response.code in (301, 302, 303, 307, 308):
                location = response.headers.get("Location")
                if not location:
                    raise ResolveError("redirect")
                url = urljoin(url, location)
                continue
            yield url, hop, response
            return
    raise ResolveError("redirect")


def probe_video(data, secret):
    # Stop at headers even if the upstream ignores Range.
    with open_media(*authorized_media(data, secret), "bytes=0-63") as (url, hop, response):
        return {"url": url, "http": response.code, "hops": hop,
                "type": response.headers.get_content_type()[:60] if response.code < 400 else ""}


def parse_input(text):
    if not isinstance(text, str) or len(text) > 6000:
        raise ResolveError("invalid")
    links = _LINK.findall(text.strip())
    if len(links) > 1:
        raise ResolveError("multiple")
    link = links[0] if links else "https://" + text.strip()
    name, url = _page(link.rstrip(".,;)】"))
    parts = urlsplit(url)
    if name == "youtube":
        ident = _identifier(name, url)
        if not ident:
            raise ResolveError("invalid")
        # A single canonical URL allows short links, embeds, shorts and watch
        # links to share one flow. Discard playlists, tracking and timestamps.
        return name, "https://www.youtube.com/watch?v=" + ident
    if parts.path == "/" or (name == "wechat" and not re.match(
            r"^/(?:sph/[^/]+|finder-preview/pages/sph|web/pages/feed|web/pages/video)/?$", parts.path)):
        raise ResolveError("invalid")
    return name, url


def mobile_share_code(text):
    """Render only an original app share link, never a media or login URL."""
    name, url = parse_input(text)
    path = urlsplit(url)
    if name == "wechat":
        supported = path.hostname == "weixin.qq.com" and re.fullmatch(r"/sph/[\w-]{1,100}/?", path.path)
    elif name == "xiaohongshu":
        supported = path.hostname in ("xhslink.com", "www.xhslink.com", "xhslink.cn") and re.fullmatch(
            r"/(?:[A-Za-z]/)?[\w-]{1,100}/?", path.path)
    else:
        return None
    if not supported or path.query:
        return None
    # Optional local renderer. Never send a share link to a QR service.
    try:
        import qrcode
        from qrcode.image.svg import SvgPathImage
    except ImportError:
        return None
    svg = qrcode.make(url, image_factory=SvgPathImage, border=4).to_string()
    return "data:image/svg+xml;base64," + base64.b64encode(svg).decode("ascii")


def _read_page(url, timeout, *, user_agent=None):
    req = Request(url, headers={"User-Agent": user_agent or f"AgentOffice/{VERSION} (local video preview)",
                                "Accept": "text/html,application/json", "Accept-Encoding": "gzip"})
    try:
        with build_opener(_NoRedirect()).open(req, timeout=timeout) as resp:
            if resp.code in (301, 302, 303, 307, 308):
                return resp.headers.get("Location") or "", ""
            if resp.headers.get_content_type() not in ("text/html", "text/plain", "application/json", "application/xhtml+xml"):
                raise ResolveError("not_page")
            stream = gzip.GzipFile(fileobj=resp) if resp.headers.get("Content-Encoding") == "gzip" else resp
            body = stream.read(MAX_PAGE + 1)
            if len(body) > MAX_PAGE:
                raise ResolveError("oversize")
            return None, body.decode("utf-8", "replace")
    except HTTPError as exc:
        exc.close()
        raise ResolveError({401: "login", 403: "denied", 404: "missing", 410: "missing",
                            412: "denied", 429: "limited"}.get(exc.code, "upstream")) from exc
    except (OSError, http.client.HTTPException, EOFError, zlib.error, ValueError) as exc:
        timeout_error = isinstance(exc.reason if isinstance(exc, URLError) else exc, TimeoutError)
        raise ResolveError("timeout" if timeout_error else "network") from exc


def _obj(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


def _get(value, *keys):
    for key in keys:
        value = _obj(value).get(key)
    return value


def _int(value):
    return int(value) if isinstance(value, (int, str)) and re.fullmatch(r"[0-9]{1,12}", str(value)) else 0


def _json(text):
    # Only decode data. Never execute inline JavaScript from a remote page.
    try:
        return json.JSONDecoder().raw_decode(text.lstrip())[0]
    except (ValueError, RecursionError):
        return None


def _state(body, key):
    m = re.search(r"\b" + re.escape(key) + r"\s*=\s*", body)
    if not m:
        return {}
    text = body[m.end():].split("</script>", 1)[0]
    data = _json(text)
    if data is None and "undefined" in text:
        # XHS emits bare JS undefined values in its serialized state.
        data = _json(re.sub(r'"(?:[^"\\]|\\.)*"|\bundefined\b',
                            lambda m: "null" if m[0] == "undefined" else m[0], text))
    return _obj(data)


def _nodes(value, depth=0):
    if depth > 14:
        return
    if isinstance(value, dict):
        yield value
        value = value.values()
    elif not isinstance(value, list):
        return
    for item in value:
        yield from _nodes(item, depth + 1)


class _PageData(HTMLParser):
    """Small subset of HTML metadata and structured data, without parsing page scripts."""

    def __init__(self, body):
        super().__init__()
        self.tags, self.data, self.sources = {}, {}, []
        self.title, self.script, self.in_title, self.in_video = "", "", False, False
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self.in_title = True
        elif tag == "script":
            self.script = a.get("id") or a.get("type") or ""
        elif tag == "meta":
            key = a.get("property") or a.get("name") or ""
            self.tags[key.lower()] = a.get("content") or ""
        elif tag == "video" or (tag == "source" and self.in_video):
            self.in_video = True
            if a.get("src"):
                self.sources.append(a["src"])

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        elif tag == "script":
            self.script = ""
        elif tag == "video":
            self.in_video = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data[:200]
        if self.script in {"__UNIVERSAL_DATA_FOR_REHYDRATION__", "SIGI_STATE", "RENDER_DATA",
                           "__NEXT_DATA__", "application/ld+json", "__NUXT_DATA__"}:
            self.data[self.script] = _json(unquote(data) if self.script == "RENDER_DATA" else data)


def _identifier(name, page):
    p = urlsplit(page)
    params = parse_qs(p.query)
    if name == "youtube":
        if PLATFORM.get(p.hostname) != name:
            return ""
        path = p.path.strip("/")
        if p.hostname == "youtu.be":
            ident = path
        elif path == "watch":
            ids = params.get("v") or []
            ident = ids[0] if len(ids) == 1 else ""
        else:
            section, _, ident = path.partition("/")
            if section not in ("shorts", "embed", "live", "v"):
                return ""
        return ident if YOUTUBE_ID.fullmatch(ident) else ""
    match = re.search({
        "douyin": r"/(?:video|note)/(\d+)",
        "bilibili": r"/video/((?:BV|av)[A-Za-z0-9]+)",
        "wechat": r"/sph/([\w-]+)",
        "xiaohongshu": r"/(?:item|explore|profile/[^/]+)/([0-9a-f]{16,32})",
        "tiktok": r"/(?:video|photo|v)/(\d+)",
    }[name], p.path, re.I)
    if match:
        return match[1]
    key = {"wechat": "id", "douyin": "modal_id"}.get(name)
    return (params.get(key) or [""])[0][:90]


class _Result:
    def __init__(self, name, page, *, ident=None):
        self.name, self.page = name, page
        self.id = _identifier(name, page) if ident is None else ident
        self.title, self.reason = "", "no_media"
        self.platform_download_allowed = None
        self.cid = 0
        self.tracks, self.seen = [], set()

    def add(self, url, kind="video", codec="", width=0, height=0, bitrate=0, *, size=0, label="", fps=0):
        if not isinstance(url, str) or len(self.tracks) >= MAX_SOURCES:
            return
        try:
            url = _media_url(self.name, url)
        except ResolveError:
            return
        if urlsplit(url).path.lower().endswith((".m3u8", ".mpd")):
            kind = "hls"
        if url in self.seen:
            return
        self.seen.add(url)
        self.tracks.append({"url": url, "kind": kind, "codec": str(codec or "")[:45],
                            "width": _int(width), "height": _int(height), "bitrate": _int(bitrate),
                            "size": _int(size), "label": str(label or "")[:32], "fps": _int(fps)})

    def response(self):
        def rank(track):
            codec = track["codec"].lower()
            return ({"video": 0, "hls": 1, "silent": 2, "audio": 3}.get(track["kind"], 4),
                    not codec.startswith(("h264", "avc", "h.264")), -track["height"], -track["bitrate"])
        return {"platform": self.name, "page_url": self.page, "id": self.id,
                **({"cid": self.cid} if self.cid else {}),
                **({"platform_download_allowed": self.platform_download_allowed}
                   if self.platform_download_allowed is not None else {}),
                "title": self.title.strip()[:180] if isinstance(self.title, str) else "",
                "status": "resolved" if self.tracks else self.reason,
                "sources": sorted(self.tracks, key=rank)}


def _bilibili(result, body, page, fetch=None):
    state = _obj(_state(body, "__INITIAL_STATE__").get("videoData"))
    part = _int((parse_qs(urlsplit(result.page).query).get("p") or ["1"])[0]) or 1
    pages = _list(state.get("pages"))
    if part > len(pages) and pages:
        result.reason = "missing"
        return
    current = _obj(pages[part - 1]) if pages else {}
    result.title = current.get("part") or state.get("title") or result.title
    play = _obj(_state(body, "__playinfo__").get("data"))
    # When the page advertises only DASH tracks, also ask for an ordinary
    # single-file rendition of the exact part, if the platform offers one.
    cid = _int(current.get("cid") if pages else state.get("cid") if part == 1 else None)
    if cid:
        result.cid = cid
    bvid = state.get("bvid") or result.id
    single = play
    if (fetch and cid and not play.get("durl") and isinstance(bvid, str)
            and re.fullmatch(r"BV[a-zA-Z0-9]{10}", bvid)):
        endpoint = f"https://api.bilibili.com/x/player/playurl?bvid={bvid}&cid={cid}&qn=64&fnval=1"
        try:
            location, raw = fetch(endpoint)
            if location is None:
                single = _obj(_get(_json(raw), "data"))
        except ResolveError as exc:
            result.reason = str(exc)
        if not play.get("dash"):
            try:
                location, raw = fetch(f"https://api.bilibili.com/x/player/playurl?bvid={bvid}&cid={cid}&qn=80&fnval=16")
                if location is None:
                    play = _obj(_get(_json(raw), "data"))
            except ResolveError as exc:
                result.reason = str(exc)
    quality = _int(single.get("quality"))
    declared = {6: "240p", 16: "360p", 32: "480p", 64: "720p", 80: "1080p"}.get(quality, "")
    fragments = _list(single.get("durl"))
    for item in fragments:
        for url in [_get(item, "url"), *_list(_get(item, "backup_url"))]:
            result.add(url, "fragment" if len(fragments) > 1 else "video",
                       size=_get(item, "size"), label=declared)
    for stream, kind in (("audio", "audio"), ("video", "silent")):
        for obj in _list(_get(play, "dash", stream)):
            obj = _obj(obj)
            urls = [obj.get("baseUrl") or obj.get("base_url"), *_list(obj.get("backupUrl") or obj.get("backup_url"))]
            for url in urls:
                result.add(url, kind, obj.get("codecs"), obj.get("width"), obj.get("height"), obj.get("bandwidth"))


def _youtube(result, body, page):
    _youtube_player(result, _state(body, "ytInitialPlayerResponse"))


def _youtube_player(result, data):
    ident = _get(data, "videoDetails", "videoId")
    if ident and result.id and ident != result.id:
        result.reason = "missing"
        return
    status = _get(data, "playabilityStatus", "status")
    if status and status != "OK":
        reason = str(_get(data, "playabilityStatus", "reason") or "")
        if status == "LOGIN_REQUIRED":
            check = re.search(r"\bbot\b|机器人|機器人|ロボット|로봇", reason, re.I)
            result.reason = "guest_check" if check else "login"
        else:
            result.reason = "denied"
        return
    result.title = _get(data, "videoDetails", "title") or result.title
    streams = _obj(data.get("streamingData"))
    restricted = bool(streams.get("restricted"))
    for key in ("formats", "adaptiveFormats"):
        tracks = _list(streams.get(key))
        if key == "adaptiveFormats":
            # Keep the default audio and common video sizes within the source
            # limit even on posts offering many translated audio tracks.
            def priority(t):
                if str(_get(t, "mimeType")).startswith("audio/"):
                    return 0 if _get(t, "audioTrack", "audioIsDefault") is not False else 3
                return 1 if _int(_get(t, "height")) in (480, 720, 1080) else 2
            tracks = sorted(tracks, key=priority)
        for track in tracks:
            track = _obj(track)
            mime = str(track.get("mimeType") or "")
            if track.get("drmFamilies") or track.get("drmTrackType") or track.get("signatureCipher") or track.get("cipher"):
                restricted = True
                continue
            if mime and not mime.startswith(("audio/", "video/")):
                continue
            if _get(track, "audioTrack", "audioIsDefault") is False:
                continue
            kind = "video" if key == "formats" else "audio" if mime.startswith("audio/") else "silent"
            result.add(track.get("url"), kind, mime.partition('codecs="')[2].split('"')[0],
                       track.get("width"), track.get("height"), track.get("bitrate"),
                       size=track.get("contentLength"), label=track.get("qualityLabel"), fps=track.get("fps"))
    result.add(streams.get("hlsManifestUrl"), "hls")
    if (restricted or streams.get("serverAbrStreamingUrl")) and not result.tracks:
        result.reason = "restricted"


def _youtube_metadata(result, fetch):
    """Public oEmbed metadata identifies the post. Its player HTML is never used."""
    if (result["status"] not in ("guest_check", "no_media", "login") or
            not YOUTUBE_ID.fullmatch(result["id"])):
        return result
    url = "https://www.youtube.com/watch?v=" + result["id"]
    endpoint = "https://www.youtube.com/oembed?" + urlencode({"format": "json", "url": url})
    try:
        location, raw = fetch(endpoint)
    except ResolveError:
        return result
    data = _obj(_json(raw))
    if (location is not None or data.get("type") != "video" or data.get("provider_name") != "YouTube"
            or not isinstance(data.get("title"), str)):
        return result
    return {**result, "title": data["title"][:180], "author": str(data.get("author_name") or "")[:100],
            "metadata_available": True}


def _xiaohongshu(result, body, page):
    notes = _obj(_get(_state(body, "__INITIAL_STATE__"), "note", "noteDetailMap"))
    note = _obj(_get(notes, result.id, "note"))
    if not note and not result.id and len(notes) == 1:
        note = _obj(_get(next(iter(notes.values())), "note"))
    result.title = note.get("title") or note.get("desc") or result.title
    if note.get("type") == "normal":
        result.reason = "gallery"
        return
    for codec, streams in _obj(_get(note, "video", "media", "stream")).items():
        for track in _list(streams):
            track = _obj(track)
            for url in [track.get("masterUrl"), *_list(track.get("backupUrls"))]:
                result.add(url, "video", track.get("videoCodec") or codec, track.get("width"),
                           track.get("height"), track.get("avgBitrate"), size=track.get("size"), fps=track.get("fps"))


def _tiktok(result, body, page):
    detail = _get(page.data.get("__UNIVERSAL_DATA_FOR_REHYDRATION__"), "__DEFAULT_SCOPE__", "webapp.video-detail")
    item = _obj(_get(detail, "itemInfo", "itemStruct") or _get(page.data.get("SIGI_STATE"), "ItemModule", result.id))
    if item.get("id") and result.id and str(item["id"]) != result.id:
        return
    result.title = item.get("desc") or result.title
    if item.get("imagePost"):
        result.reason = "gallery"
        return
    if item.get("allowDownload") is False:
        result.reason = "download_disabled"
        return
    if item.get("privateItem") or item.get("forFriend"):
        result.reason = "denied"
        return
    video = _obj(item.get("video"))
    for rate in _list(video.get("bitrateInfo")):
        addr = _obj(_get(rate, "PlayAddr"))
        for url in _list(addr.get("UrlList")):
            result.add(url, "video", _get(rate, "CodecType"), addr.get("Width"), addr.get("Height"), _get(rate, "Bitrate"),
                       size=addr.get("DataSize"), fps=_get(rate, "FPS"))
    for field in ("playAddr", "downloadAddr"):
        result.add(video.get(field), "video", video.get("codecType"), video.get("width"), video.get("height"))


def _douyin_protected(obj):
    return any(obj.get(key) for key in ("is_drm", "isDrm", "drm", "is_encrypted", "isEncrypted"))


def _douyin_post(result, item):
    video = _obj(item.get("video"))
    key = item.get("aweme_id") or item.get("awemeId")
    if not result.id or str(key) != result.id:
        return
    status = _obj(item.get("status"))
    controls = _obj(item.get("video_control") or item.get("videoControl"))
    if (_douyin_protected(video) or item.get("is_paid_video") or item.get("isPaidVideo")
            or status.get("is_private") or status.get("isPrivate") or status.get("is_delete") or status.get("isDelete")
            or controls.get("allow_play") is False or controls.get("allowPlay") is False):
        result.reason = "denied"
        return
    result.title = item.get("desc") or result.title
    # A disabled platform download does not describe the public player's
    # renditions. Never offer the platform download variant in this state.
    allowed = controls.get("allow_download", controls.get("allowDownload"))
    if isinstance(allowed, bool) and result.platform_download_allowed is not False:
        result.platform_download_allowed = allowed
    if result.platform_download_allowed is False:
        result.reason = "download_disabled"
    rates = _list(video.get("bit_rate") or video.get("bitRate"))
    protected = False
    for rate in [*rates, video]:
        rate = _obj(rate)
        gear = str(rate.get("gear_name") or rate.get("gearName") or "")
        if gear.startswith("pay_") or _douyin_protected(rate):
            protected = True
            continue
        for field in ("play_addr", "playAddr", "play_addr_h264", "play_addr_265", "download_addr", "downloadAddr"):
            original = field in ("download_addr", "downloadAddr")
            if original and result.platform_download_allowed is False:
                continue
            addr = rate.get(field)
            if not addr:
                continue
            if _douyin_protected(_obj(addr)):
                protected = True
                continue
            urls = _list(addr) or _list(_get(addr, "url_list") or _get(addr, "urlList"))
            codec = "H.265" if rate.get("is_h265") or rate.get("is_bytevc1") else "H.264" if rate is not video else ""
            # The generic player URL can be adaptive. Keep the explicit renditions
            # and the platform's original download when available.
            if rate is video and rates and not original and result.tracks:
                continue
            for url in urls or [addr]:
                if _douyin_protected(_obj(url)):
                    protected = True
                    continue
                result.add(_get(url, "src") or url, "video", codec, _get(addr, "width") or video.get("width"),
                           _get(addr, "height") or video.get("height"), rate.get("bit_rate"),
                           size=_get(addr, "data_size"), fps=rate.get("FPS"),
                           label="original" if original else "playback")
    if protected and not result.tracks:
        result.reason = "restricted"


def _douyin(result, body, page):
    for data in (_state(body, "_ROUTER_DATA"), page.data.get("RENDER_DATA"),
                 _state(body, "__INITIAL_STATE__"), page.data.get("__NEXT_DATA__")):
        for item in _nodes(data):
            _douyin_post(result, item)
            if result.tracks or result.reason in ("denied", "restricted", "download_disabled"):
                return


def _public_media(platform, post_id):
    pattern = YOUTUBE_ID if platform == "youtube" else r"[0-9]{5,25}"
    if platform not in ("douyin", "tiktok", "youtube") or not re.fullmatch(pattern, post_id):
        return {}
    helper = Path(__file__).resolve().parent / "scripts/video/public-media.cjs"
    try:
        proc = subprocess.run(["node", str(helper), platform, post_id], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=47, check=False)
        return _obj(json.loads(proc.stdout)) if proc.returncode == 0 else {"unavailable": True}
    except (OSError, ValueError):
        return {"unavailable": True}
    except subprocess.TimeoutExpired:
        return {}


def _load_public_formats(data):
    platform, ident = data["platform"], data["id"]
    if platform == "youtube":
        # A shell without a player response can load formats after navigation.
        # A sign-in, verification request or restriction is a final result.
        if data["status"] != "no_media" or not YOUTUBE_ID.fullmatch(ident):
            return data
        item = _public_media(platform, ident)
        status = _get(item, "playabilityStatus", "status")
        if not status or (status == "OK" and _get(item, "videoDetails", "videoId") != ident):
            return data
        result = _Result(platform, data["page_url"])
        result.title = data["title"]
        _youtube_player(result, item)
        return result.response()
    check_player = data["status"] in ("resolved", "no_media") or (
        platform == "douyin" and data["status"] == "download_disabled")
    if platform not in ("douyin", "tiktok") or not ident or not check_player:
        return data
    item = _public_media(platform, ident)
    if item.get("denied"):
        return {**data, "status": "download_disabled", "sources": []}
    if item.get("restricted"):
        return {**data, "status": "restricted", "sources": []}
    if item.get("unavailable") and not data["sources"]:
        return {**data, "status": "browser"}
    if platform == "douyin" and item.get("aweme_id") == ident:
        result = _Result(platform, data["page_url"])
        result.title = data.get("title", "")
        result.platform_download_allowed = data.get("platform_download_allowed")
        _douyin_post(result, item)
        if result.reason in ("denied", "restricted"):
            return result.response()
        if result.tracks:
            return {**result.response(), "_origin": "https://open.douyin.com/"}
        if result.platform_download_allowed is False:
            # If the dynamic response only carries the flag, retain confirmed
            # public play fields from this post, never a stale download link.
            tracks = [t for t in data["sources"] if t.get("label") == "playback"]
            return {**data, "platform_download_allowed": False, "sources": tracks,
                    "status": "resolved" if tracks else "download_disabled"}
    if platform == "tiktok" and item.get("id") == ident:
        result = _Result(platform, data["page_url"])
        video = _obj(item.get("video_info"))
        meta = _obj(video.get("meta"))
        for url in _list(video.get("url_list")):
            result.add(url, "video", "", meta.get("width"), meta.get("height"), meta.get("bitrate"))
        data["sources"] = [*result.tracks, *(t for t in data["sources"] if t["url"] not in result.seen)][:MAX_SOURCES]
        if data["sources"]:
            data["status"] = "resolved"
    return data


def _wechat(result, body, page):
    result.reason = "preview"
    # Only use openly published media. A share code, QR code or player URL is not a file.
    for state in (_state(body, "__INITIAL_STATE__"), page.data.get("__NEXT_DATA__")):
        for obj in _nodes(state):
            if obj.get("encrypted") or obj.get("isEncrypted") or obj.get("decodeKey"):
                continue
            for field in ("videoUrl", "playUrl", "video_url"):
                result.add(obj.get(field))


_EXTRACT = {"douyin": _douyin, "youtube": _youtube,
            "wechat": _wechat, "xiaohongshu": _xiaohongshu, "tiktok": _tiktok}


def extract(name, url, body, fetch=None):
    result = _Result(name, url)
    page = _PageData(body)
    result.title = page.tags.get("og:title") or page.title
    if re.search(r"验证码|安全验证|访问验证|captcha|verify you are human", page.title, re.I):
        result.reason = "verify"
    elif name == "xiaohongshu" and urlsplit(url).path.startswith("/404"):
        result.reason = "missing"
    else:
        if name == "bilibili":
            _bilibili(result, body, page, fetch)
        else:
            _EXTRACT[name](result, body, page)
        if result.reason in ("no_media", "preview"):
            for source in page.sources:
                result.add(source)
            for node in _nodes(page.data.get("application/ld+json")):
                if node.get("@type") == "VideoObject":
                    result.add(node.get("contentUrl"))
            for field in ("og:video:secure_url", "og:video:url", "og:video", "twitter:player:stream"):
                url = page.tags.get(field, "")
                if url.lower().split("?")[0].endswith((".mp4", ".m3u8", ".webm", ".mov")):
                    result.add(url)
    return result.response()


def resolve_video(text):
    name, url = parse_input(text)
    seen = set()
    deadline = time.monotonic() + 42
    result = _Result(name, url)

    def fetch(page_url):
        left = deadline - time.monotonic()
        if left <= 0:
            raise ResolveError("timeout")
        return _read_page(page_url, min(20, left))

    try:
        for _ in range(MAX_HOPS + 1):
            if url in seen:
                raise ResolveError("redirect")
            seen.add(url)
            location, body = fetch(url)
            if location is None:
                info = _load_public_formats(extract(name, url, body, fetch))
                if name == "youtube":
                    return _youtube_metadata(info, fetch)
                return info
            if not location:
                raise ResolveError("redirect")
            _, url = _page(urljoin(url, location), name)
            parts = urlsplit(url)
            if parts.path.startswith("/404"):
                raise ResolveError("missing")
            if parts.path.startswith(("/login", "/passport", "/accounts/login")):
                raise ResolveError("login")
            if parts.path == "/" and not _identifier(name, url):
                raise ResolveError("missing")
            result = _Result(name, url)
        raise ResolveError("redirect")
    except ResolveError as exc:
        result.reason = str(exc)
        return result.response()
