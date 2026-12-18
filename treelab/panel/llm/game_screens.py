"""How a video game really looks: Steam screenshots, their palette and one contact sheet for the model.

A game's site and key art are marketing; the tree should look like the game (Hunt reads right only from gameplay screenshots).
Steam's store API gives the screenshots of any game; the palette is k-means over all their pixels, greys included:
the brightest pixels alone make a cartoon palette of a muted game.
"""
import base64
import io
import json
import random
import urllib.error
import urllib.parse

from PIL import Image

from treelab.panel.llm.site_colors import SiteError, _fetch_bytes

SEARCH_URL = "https://store.steampowered.com/api/storesearch/?"
DETAILS_URL = "https://store.steampowered.com/api/appdetails?filters=screenshots&appids="
CDN_HOSTS = ("shared.fastly.steamstatic.com", "shared.cloudflare.steamstatic.com", "shared.akamai.steamstatic.com")
MAX_JSON_BYTES = 2_000_000
MAX_SCREEN_BYTES = 600_000
SCREEN_COUNT = 6
SAMPLE_SIZE = (64, 36)
PALETTE_COLORS = 8
KMEANS_ITERATIONS = 12
SHEET_COLUMNS = 3
SHEET_TILE = (400, 225)
SHEET_QUALITY = 80
KMEANS_SEED = 7


class ScreensError(RuntimeError):
    pass


def _json(url):
    data, _ = _fetch_bytes(url, MAX_JSON_BYTES)
    return json.loads(data.decode("utf-8", "replace"))


def find_game(title):
    """(app id, Steam name) of the best match, the base game before its DLCs."""
    found = _json(SEARCH_URL + urllib.parse.urlencode({"term": title, "l": "english", "cc": "US"})).get("items") or []
    if not found:
        raise ScreensError(f"в Steam нет игры «{title}»")
    return found[0]["id"], found[0]["name"]


def _screen(path):
    """One screenshot thumbnail, trying the Steam CDN mirrors in turn (Akamai is flaky from here)."""
    parts = urllib.parse.urlsplit(path)
    for host in CDN_HOSTS:
        try:
            data, _ = _fetch_bytes(urllib.parse.urlunsplit(parts._replace(netloc=host)), MAX_SCREEN_BYTES)
        except (SiteError, urllib.error.URLError, OSError, ValueError):
            continue
        if data.startswith(b"\xff\xd8\xff") and len(data) <= MAX_SCREEN_BYTES:
            return data
    return None


def steam_screens(title):
    """{"app_id", "name", "images": [JPEG bytes]} of up to SCREEN_COUNT screenshots."""
    app_id, name = find_game(title)
    details = _json(DETAILS_URL + str(app_id)).get(str(app_id)) or {}
    paths = [shot.get("path_thumbnail") for shot in (details.get("data") or {}).get("screenshots") or []]
    images = [image for image in (_screen(path) for path in paths[:SCREEN_COUNT] if path) if image]
    if not images:
        raise ScreensError(f"не скачались скриншоты «{name}»")
    return {"app_id": app_id, "name": name, "images": images}


def _pixels(images):
    pixels = []
    for data in images:
        with Image.open(io.BytesIO(data)) as image:
            pixels.extend(image.convert("RGB").resize(SAMPLE_SIZE).getdata())
    return pixels


def screens_palette(images):
    """[{"hex", "share"}] of PALETTE_COLORS clusters over every pixel of the screenshots, biggest first."""
    pixels = _pixels(images)
    rng = random.Random(KMEANS_SEED)
    centers = rng.sample(pixels, min(PALETTE_COLORS, len(pixels)))
    counts = [0] * len(centers)
    for _ in range(KMEANS_ITERATIONS):
        sums = [[0, 0, 0] for _ in centers]
        counts = [0] * len(centers)
        for pixel in pixels:
            nearest = min(range(len(centers)), key=lambda index: sum((a - b) ** 2 for a, b in zip(centers[index], pixel)))
            counts[nearest] += 1
            for channel in range(3):
                sums[nearest][channel] += pixel[channel]
        centers = [tuple(total / counts[index] for total in sums[index]) if counts[index] else centers[index]
                   for index in range(len(centers))]
    palette = [{"hex": "#%02x%02x%02x" % tuple(round(channel) for channel in center), "share": round(count / len(pixels), 3)}
               for center, count in zip(centers, counts) if count]
    return sorted(palette, key=lambda color: -color["share"])


def contact_sheet(images):
    """The screenshots as one JPEG grid (data URL): the gateway shows the model a single picture."""
    rows = (len(images) + SHEET_COLUMNS - 1) // SHEET_COLUMNS
    columns = min(SHEET_COLUMNS, len(images))
    sheet = Image.new("RGB", (columns * SHEET_TILE[0], rows * SHEET_TILE[1]))
    for index, data in enumerate(images):
        with Image.open(io.BytesIO(data)) as image:
            tile = image.convert("RGB").resize(SHEET_TILE)
        sheet.paste(tile, ((index % SHEET_COLUMNS) * SHEET_TILE[0], (index // SHEET_COLUMNS) * SHEET_TILE[1]))
    buffer = io.BytesIO()
    sheet.save(buffer, "JPEG", quality=SHEET_QUALITY)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()
