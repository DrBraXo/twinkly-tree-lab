"""Brand colors measured on an official site: hex and rgb() in its HTML, inline SVG and CSS, counted by use.

Text search rarely states a sub-brand's colors, so a model fills the gap with the parent brand's (Yandex Crowd
came out Yandex red; its site is violet, pink and yellow). The site itself is the source, as done by hand on 01.12.
The URL comes from a model: only public http(s) hosts are fetched, redirects included (no requests into the LAN).
"""
import base64
import collections
import ipaddress
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT_SECONDS = 20
READ_TIMEOUT_SECONDS = 8
READ_PART_BYTES = 65536
MAX_PAGE_BYTES = 2_000_000
MAX_STYLESHEETS = 6
MAX_COLORS = 8
MIN_SATURATION = 0.25
MIN_BRIGHTNESS = 40
MERGE_DISTANCE = 48
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_13_6) AppleWebKit/605.1.15 (KHTML, like Gecko)"

HEX6 = re.compile(r"#([0-9a-fA-F]{6})(?![0-9a-fA-F])")
HEX3 = re.compile(r"#([0-9a-fA-F]{3})(?![0-9a-fA-F])")
RGB = re.compile(r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})")
STYLESHEET = re.compile(r"<link[^>]+href=[\"']([^\"']+\.css[^\"']*)[\"']", re.I)
COVER_META = re.compile(r"<meta[^>]+(?:property|name)=[\"'](?:og:image|twitter:image)[\"'][^>]*>", re.I)
META_CONTENT = re.compile(r"content=[\"']([^\"']+)[\"']", re.I)
MAX_COVER_BYTES = 1_500_000
IMAGE_TAG = re.compile(r"<img[^>]+>", re.I)
ICON_LINK = re.compile(r"<link[^>]+rel=[\"'][^\"']*icon[^\"']*[\"'][^>]*>", re.I)
SOURCE = re.compile(r"(?:src|href)=[\"']([^\"']+)[\"']", re.I)
MAX_LOGO_ASSETS = 4
MAX_LOGO_BYTES = 500_000
LOGO_WEIGHT = 25
COVER_TYPES = ((b"\xff\xd8\xff", "jpeg"), (b"\x89PNG\r\n\x1a\n", "png"))


class SiteError(RuntimeError):
    pass


def _check_public(url):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise SiteError(f"not a web address: {url}")
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parts.hostname, parts.port or 443)}
    except socket.gaierror as error:
        raise SiteError(f"{parts.hostname} does not resolve") from error
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if not ip.is_global:
            raise SiteError(f"{parts.hostname} points into a private network ({ip})")


class PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        _check_public(new_url)
        return super().redirect_request(request, response, code, message, headers, new_url)


def _fetch_bytes(url, limit):
    """Reads in parts until the end, the limit or the deadline: some sites stream a page and never close it,
    and a plain read(limit) then times out with the whole page already received."""
    _check_public(url)
    opener = urllib.request.build_opener(PublicRedirects)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    deadline = time.monotonic() + TIMEOUT_SECONDS
    parts, size = [], 0
    with opener.open(request, timeout=READ_TIMEOUT_SECONDS) as response:
        while size <= limit and time.monotonic() < deadline:
            try:
                part = response.read1(READ_PART_BYTES)
            except socket.timeout:
                if parts:
                    break
                raise
            if not part:
                break
            parts.append(part)
            size += len(part)
        return b"".join(parts), response.geturl()


def _fetch(url):
    data, final_url = _fetch_bytes(url, MAX_PAGE_BYTES)
    return data[:MAX_PAGE_BYTES].decode("utf-8", "replace"), final_url


def _cover(html, page_url):
    """The site's share picture (og:image) as a data URL: key art for games, the brand's look for services."""
    for tag in COVER_META.findall(html):
        content = META_CONTENT.search(tag)
        if not content:
            continue
        try:
            data, _ = _fetch_bytes(urllib.parse.urljoin(page_url, content.group(1)), MAX_COVER_BYTES)
        except (SiteError, urllib.error.URLError, OSError, ValueError):
            continue
        if len(data) > MAX_COVER_BYTES:
            continue
        for signature, kind in COVER_TYPES:
            if data.startswith(signature):
                return f"data:image/{kind};base64,{base64.b64encode(data).decode()}"
    return None


def _channels(hex_color):
    return tuple(int(hex_color[index:index + 2], 16) for index in (0, 2, 4))


def _count(text, counter):
    for value in HEX6.findall(text):
        counter[_channels(value.lower())] += 1
    for value in HEX3.findall(text):
        counter[_channels("".join(digit * 2 for digit in value.lower()))] += 1
    for red, green, blue in RGB.findall(text):
        counter[tuple(min(255, int(channel)) for channel in (red, green, blue))] += 1


def _is_brand_like(color):
    """Greys, near-black and near-white are page chrome, not brand: on LEDs they would all read as white."""
    top = max(color)
    return top >= MIN_BRIGHTNESS and (top - min(color)) / top >= MIN_SATURATION


def _merge(counter):
    groups = []
    for color, uses in counter.most_common():
        for group in groups:
            if sum((a - b) ** 2 for a, b in zip(group["color"], color)) ** 0.5 < MERGE_DISTANCE:
                group["uses"] += uses
                break
        else:
            groups.append({"color": color, "uses": uses})
    return sorted(groups, key=lambda group: -group["uses"])


def site_snapshot(url):
    """{"palette": [{"hex", "share"}] most used first, "cover": data URL or None} from one visit to the site.

    Logos and icons weigh most: they are the brand, the rest of the page is chrome. An SVG logo is text, so its
    fills are exact; a raster logo becomes the cover picture when the site has no og:image."""
    html, final_url = _fetch(url)
    cover = _cover(html, final_url)
    logo_counter = collections.Counter()
    for asset_url in _logo_assets(html, final_url):
        try:
            data, _ = _fetch_bytes(asset_url, MAX_LOGO_BYTES)
        except (SiteError, urllib.error.URLError, OSError, ValueError):
            continue
        head = data[:300].lstrip().lower()
        if head.startswith(b"<svg") or head.startswith(b"<?xml"):
            _count(data[:MAX_LOGO_BYTES].decode("utf-8", "replace"), logo_counter)
        elif cover is None and len(data) <= MAX_LOGO_BYTES:
            cover = next((f"data:image/{kind};base64,{base64.b64encode(data).decode()}"
                          for signature, kind in COVER_TYPES if data.startswith(signature)), None)
    return {"palette": _palette(html, final_url, logo_counter), "cover": cover}


def _logo_assets(html, page_url):
    """Logo images first (an <img> that says "logo" anywhere in its tag), then the site icons."""
    logos = [SOURCE.search(tag) for tag in IMAGE_TAG.findall(html) if "logo" in tag.lower()]
    icons = [SOURCE.search(tag) for tag in ICON_LINK.findall(html)]
    urls = []
    for match in logos + icons:
        if match:
            url = urllib.parse.urljoin(page_url, match.group(1))
            if url not in urls:
                urls.append(url)
    return urls[:MAX_LOGO_ASSETS]


def _palette(html, final_url, logo_counter):
    """Brand-like colors of the page and its stylesheets, logo colors weighted up."""
    counter = collections.Counter()
    _count(html, counter)
    for link in STYLESHEET.findall(html)[:MAX_STYLESHEETS]:
        try:
            _count(_fetch(urllib.parse.urljoin(final_url, link))[0], counter)
        except (SiteError, urllib.error.URLError, OSError, ValueError):
            continue
    for color, uses in logo_counter.items():
        counter[color] += uses * LOGO_WEIGHT
    brand = collections.Counter({color: uses for color, uses in counter.items() if _is_brand_like(color)})
    groups = _merge(brand)[:MAX_COLORS]
    total = sum(group["uses"] for group in groups)
    return [{"hex": "#%02x%02x%02x" % group["color"], "share": round(group["uses"] / total, 3)} for group in groups]
