"""Edits of finished movies, for any effect: speed, brightness, recolor, reverse, spin. Frames in, frames out.

Every edit keeps the loop seamless: resampling wraps the last frame into the first, a spin makes whole turns.
Colors are matched by chroma (the color with brightness divided out), so a recolor keeps every LED's own
brightness: dark stays dark, a glint stays a glint, only the hue family changes.
"""
import bisect
import random

from treelab.tree_kit import angle_turns, normalized_heights, srgb_to_led

BYTES_PER_LED = 3
FPS = 15
MAX_FRAMES = 3382
SPEED_RANGE = (0.25, 4.0)
BRIGHTNESS_RANGE = (0.3, 1.6)
BRIGHTNESS_GAMMA = 2.2
SPIN_TURNS_RANGE = (-4, 4)
DARK_LEVEL = 10
PALETTE_SAMPLE_PIXELS = 20000
PALETTE_COLORS = 6
KMEANS_ITERATIONS = 10
KMEANS_SEED = 11
SPIN_BANDS = 12
LED_GAMMA = 2.2


class EditError(ValueError):
    pass


def split_frames(data, led_count):
    size = led_count * BYTES_PER_LED
    if len(data) % size:
        raise EditError(f"{len(data)} bytes is not a whole number of {led_count}-LED frames")
    return [data[offset:offset + size] for offset in range(0, len(data), size)]


def _blend(first, second, share):
    keep = 1.0 - share
    return bytes(round(a * keep + b * share) for a, b in zip(first, second))


def resample(frames, factor):
    """factor > 1 plays faster (fewer frames), < 1 slower; in-between frames are blended across the loop seam."""
    count = len(frames)
    new_count = max(2, round(count / factor))
    if new_count == count:
        return list(frames)
    result = []
    for index in range(new_count):
        position = index * count / new_count
        low = int(position)
        share = position - low
        result.append(frames[low] if share < 1e-6 else _blend(frames[low], frames[(low + 1) % count], share))
    return result


def scale_brightness(frames, factor):
    """Perceptual factor: LED output is linear, so 'twice as bright to the eye' is not twice the value."""
    multiplier = factor ** BRIGHTNESS_GAMMA
    table = bytes(min(255, round(value * multiplier)) for value in range(256))
    return [frame.translate(table) for frame in frames]


def _chroma(color):
    top = max(color)
    return tuple(channel / top for channel in color) if top else (0.0, 0.0, 0.0)


def _distance(first, second):
    return sum((a - b) ** 2 for a, b in zip(first, second))


def _pixels(frames):
    for frame in frames:
        for offset in range(0, len(frame), BYTES_PER_LED):
            yield tuple(frame[offset:offset + BYTES_PER_LED])


def measure_palette(frames, colors=PALETTE_COLORS):
    """[{"hex" (as seen on a screen), "led" (chroma at full peak), "share"}] of the lit LEDs, biggest first."""
    lit = [pixel for pixel in _pixels(frames[::max(1, len(frames) * len(frames[0]) // BYTES_PER_LED // PALETTE_SAMPLE_PIXELS)])
           if max(pixel) > DARK_LEVEL]
    if not lit:
        return []
    chromas = [_chroma(pixel) for pixel in lit]
    rng = random.Random(KMEANS_SEED)
    centers = rng.sample(chromas, min(colors, len(set(chromas))))
    counts = [0] * len(centers)
    for _ in range(KMEANS_ITERATIONS):
        sums = [[0.0, 0.0, 0.0] for _ in centers]
        counts = [0] * len(centers)
        for chroma in chromas:
            nearest = min(range(len(centers)), key=lambda index: _distance(centers[index], chroma))
            counts[nearest] += 1
            for channel in range(3):
                sums[nearest][channel] += chroma[channel]
        centers = [_chroma(tuple(total / counts[index] for total in sums[index])) if counts[index] else centers[index]
                   for index in range(len(centers))]
    palette = []
    for center, count in zip(centers, counts):
        if count:
            led = tuple(round(channel * 255) for channel in center)
            screen = tuple(round(255 * (channel / 255) ** (1 / LED_GAMMA)) for channel in led)
            palette.append({"hex": "#%02x%02x%02x" % screen, "led": led, "share": round(count / len(chromas), 3)})
    return sorted(palette, key=lambda color: -color["share"])


def hex_to_led_chroma(value):
    srgb = tuple(int(value[index:index + 2], 16) for index in (1, 3, 5))
    return _chroma(srgb_to_led(srgb))


def recolor(frames, mapping):
    """mapping: [(source LED chroma, target LED chroma)]. Each lit LED blends the targets of its two nearest
    sources (by chroma), weighted by closeness, and keeps its own brightness."""
    if not mapping:
        return list(frames)
    sources = [_chroma(source) for source, _ in mapping]
    targets = [target for _, target in mapping]
    cache = {}

    def remap(pixel):
        top = max(pixel)
        if top <= DARK_LEVEL // 2:
            return pixel
        chroma = _chroma(pixel)
        key = tuple(round(channel * 32) for channel in chroma)
        if key not in cache:
            ranked = sorted(range(len(sources)), key=lambda index: _distance(sources[index], chroma))[:2]
            weights = [1.0 / (_distance(sources[index], chroma) + 1e-3) for index in ranked]
            total = sum(weights)
            mixed = [sum(weight * targets[index][channel] for weight, index in zip(weights, ranked)) / total
                     for channel in range(3)]
            cache[key] = _chroma(tuple(mixed)) if max(mixed) else (0.0, 0.0, 0.0)
        return tuple(min(255, round(channel * top)) for channel in cache[key])

    result = []
    for frame in frames:
        out = bytearray(len(frame))
        for offset in range(0, len(frame), BYTES_PER_LED):
            out[offset:offset + BYTES_PER_LED] = bytes(remap(tuple(frame[offset:offset + BYTES_PER_LED])))
        result.append(bytes(out))
    return result


def spin(frames, turns, points):
    """Rotates the whole picture around the trunk, whole turns per loop; each LED takes the color of the LED
    nearest to its own place turned back, in its own height band."""
    if not turns:
        return list(frames)
    heights = normalized_heights(points)
    angles = angle_turns(points)
    bands = [[] for _ in range(SPIN_BANDS)]
    for index, height in enumerate(heights):
        bands[min(SPIN_BANDS - 1, int(height * SPIN_BANDS))].append((angles[index], index))
    for band in bands:
        band.sort()
    band_of = {index: band for band in bands for _, index in band}
    band_angles = {id(band): [angle for angle, _ in band] for band in bands}
    count = len(frames)
    result = []
    for frame_index, frame in enumerate(frames):
        offset = turns * frame_index / count
        out = bytearray(len(frame))
        for index, angle in enumerate(angles):
            band = band_of[index]
            wanted = (angle - offset) % 1.0
            keys = band_angles[id(band)]
            position = bisect.bisect_left(keys, wanted) % len(band)
            before = (position - 1) % len(band)
            pick = min((position, before), key=lambda slot: min(abs(keys[slot] - wanted), 1 - abs(keys[slot] - wanted)))
            source = band[pick][1]
            out[index * BYTES_PER_LED:(index + 1) * BYTES_PER_LED] = frame[source * BYTES_PER_LED:(source + 1) * BYTES_PER_LED]
        result.append(bytes(out))
    return result


def normalize_edits(raw, palette):
    """Clean edit plan from model output: clamps, palette lookups; raises EditError when nothing sensible remains."""
    if not isinstance(raw, dict):
        raise EditError("edits must be a JSON object")

    def number(key, default, low, high):
        try:
            return min(high, max(low, float(raw.get(key, default))))
        except (TypeError, ValueError):
            return default

    mapping = []
    for pair in raw.get("recolor") or []:
        if not isinstance(pair, dict):
            continue
        source, target = str(pair.get("from", "")), str(pair.get("to", ""))
        known = next((color for color in palette if color["hex"].lower() == source.lower()), None)
        if known is None or len(target) != 7 or not target.startswith("#"):
            continue
        try:
            mapping.append((known["led"], hex_to_led_chroma(target)))
        except ValueError:
            continue
    edits = {"speed": number("speed", 1.0, *SPEED_RANGE), "brightness": number("brightness", 1.0, *BRIGHTNESS_RANGE),
             "reverse": bool(raw.get("reverse")), "spin_turns": int(number("spin_turns", 0, *SPIN_TURNS_RANGE)),
             "recolor": mapping}
    unchanged = (edits["speed"] == 1.0 and edits["brightness"] == 1.0 and not edits["reverse"]
                 and not edits["spin_turns"] and not mapping)
    if unchanged:
        raise EditError("в плане правки нет ни одного изменения")
    return edits


def apply_edits(frames, edits, points):
    result = recolor(frames, edits["recolor"])
    if edits["brightness"] != 1.0:
        result = scale_brightness(result, edits["brightness"])
    if edits["speed"] != 1.0:
        result = resample(result, edits["speed"])
    if edits["reverse"]:
        result = result[::-1]
    if edits["spin_turns"]:
        result = spin(result, edits["spin_turns"], points)
    if len(result) > MAX_FRAMES:
        raise EditError(f"после замедления {len(result)} кадров, а ёлка вмещает {MAX_FRAMES}: попроси замедлить меньше")
    return result


def describe_edits(edits):
    parts = []
    if edits["recolor"]:
        parts.append("перекраска")
    if edits["speed"] != 1.0:
        parts.append(f"скорость ×{edits['speed']:.2f}".rstrip("0").rstrip("."))
    if edits["brightness"] != 1.0:
        parts.append(f"яркость ×{edits['brightness']:.2f}".rstrip("0").rstrip("."))
    if edits["reverse"]:
        parts.append("задом наперёд")
    if edits["spin_turns"]:
        parts.append(f"вращение {edits['spin_turns']:+d} об. за цикл")
    return ", ".join(parts)


def seconds(frames):
    return len(frames) / FPS


def close_loop(frames, seconds=2.0):
    """For movies that were not made as loops: the last seconds crossfade into the first ones, so the jump from the
    end back to the start disappears; the movie gets that much shorter."""
    overlap = min(len(frames) // 3, round(seconds * FPS))
    if overlap < 2:
        return list(frames)
    body = list(frames[overlap:len(frames) - overlap])
    tail, head = frames[len(frames) - overlap:], frames[:overlap]
    joined = [_blend(tail[index], head[index], (index + 1) / (overlap + 1)) for index in range(overlap)]
    return body + joined


def frames_from_rate(frames, source_fps):
    """Imported movies run at their own rate; ours is FPS."""
    return resample(frames, source_fps / FPS) if source_fps and abs(source_fps - FPS) > 0.01 else list(frames)


def hue_note(palette):
    return ", ".join(f"{color['hex']} {round(color['share'] * 100)}%" for color in palette)

