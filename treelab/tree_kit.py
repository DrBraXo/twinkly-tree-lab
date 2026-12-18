"""Shared building blocks for Twinkly tree movies: math, periodic noise, layout, colors.

Every noise is periodic so a movie built from whole periods loops seamlessly.
"""
import json
import math

HEIGHT_PERCENTILE = 0.02
LED_GAMMA = 2.2


def smooth(value):
    return value * value * (3 - 2 * value)


def smoothstep(edge_low, edge_high, value):
    return smooth(min(1.0, max(0.0, (value - edge_low) / (edge_high - edge_low))))


def lerp(a, b, share):
    return a + (b - a) * share


def lerp_color(color_a, color_b, share):
    return tuple(lerp(a, b, share) for a, b in zip(color_a, color_b))


def to_bytes(color):
    return bytes(min(255, max(0, round(channel))) for channel in color)


def srgb_to_led(color):
    """LED brightness is linear in the value sent, so screen (sRGB) colors are gamma-decoded first."""
    return tuple(255 * (channel / 255) ** LED_GAMMA for channel in color)


def saturate_led(color):
    """Drops the white part (the smallest channel) and restores brightness: on LEDs any third channel reads as white."""
    white = min(color)
    pure = tuple(channel - white for channel in color)
    peak = max(pure)
    return tuple(channel * max(color) / peak for channel in pure) if peak else color


def led_color(srgb, peak=255):
    """A screen/brand color as a pure LED color (gamma-decoded, white part dropped) with its peak channel at peak."""
    color = saturate_led(srgb_to_led(srgb))
    return tuple(channel * peak / max(color) for channel in color)


def led_value(srgb, peak, keep_white):
    """A measured screen color at peak: keep_white of its white part kept (muted game worlds), the rest saturated."""
    linear = srgb_to_led(srgb)
    color = lerp_color(saturate_led(linear), linear, keep_white)
    top = max(color)
    return tuple(round(channel * peak / top) for channel in color)


def palette_groups(sources):
    """(group, ((name, srgb, peak, keep_white), ...)) sources as LED colors: (groups, {name: color})."""
    groups = tuple((group, tuple((name, led_value(srgb, peak, keep_white)) for name, srgb, peak, keep_white in bands))
                   for group, bands in sources)
    return groups, {name: color for _, bands in groups for name, color in bands}


def fade_through_dark(color_from, color_to, share, fade_out_end=0.6, fade_in_start=0.4):
    """Near-complementary colors blend into grey-white on LEDs: fade one out first, the other in from dark."""
    leaving = 1 - smoothstep(0.0, fade_out_end, share)
    arriving = smoothstep(fade_in_start, 1.0, share)
    return tuple(a * leaving + b * arriving for a, b in zip(color_from, color_to))


def gradient(stops, position):
    """Smooth color between (position, color) stops sorted by position; clamps outside."""
    if position <= stops[0][0]:
        return stops[0][1]
    for (low, low_color), (high, high_color) in zip(stops, stops[1:]):
        if position <= high:
            return lerp_color(low_color, high_color, smoothstep(low, high, position) if high > low else 1.0)
    return stops[-1][1]


def dimmed(color, light):
    return tuple(channel * light for channel in color)


def glow(distance, core, reach):
    """Solid inside core, gone at reach: a small object needs a core or it fades out between LEDs."""
    return 1.0 - smoothstep(core, reach, distance)


def circular_turns(a, b):
    """Distance between two angles in turns, the short way round."""
    offset = (a - b) % 1.0
    return min(offset, 1.0 - offset)


def on_cone(turn, height, radius_at):
    """The point on the tree's surface at an angle (turns) and a normalized height."""
    angle = (turn - 0.5) * 2 * math.pi
    radius = radius_at(min(max(height, 0.0), 1.0))
    return radius * math.cos(angle), height, radius * math.sin(angle)


class Noise1D:
    def __init__(self, period, rng):
        self.period = period
        self.values = [rng.random() for _ in range(period)]

    def sample(self, position):
        cell = math.floor(position)
        share = smooth(position - cell)
        return lerp(self.values[cell % self.period], self.values[(cell + 1) % self.period], share)


class Noise2D:
    def __init__(self, period_u, period_v, rng):
        self.period_u, self.period_v = period_u, period_v
        self.values = [rng.random() for _ in range(period_u * period_v)]

    def value(self, u, v):
        return self.values[(u % self.period_u) * self.period_v + v % self.period_v]

    def sample(self, u, v):
        u0, v0 = math.floor(u), math.floor(v)
        su, sv = smooth(u - u0), smooth(v - v0)
        top = lerp(self.value(u0, v0), self.value(u0 + 1, v0), su)
        bottom = lerp(self.value(u0, v0 + 1), self.value(u0 + 1, v0 + 1), su)
        return lerp(top, bottom, sv)


class Noise3D:
    def __init__(self, period_u, period_v, period_w, rng):
        self.periods = (period_u, period_v, period_w)
        self.values = [rng.random() for _ in range(period_u * period_v * period_w)]

    def value(self, u, v, w):
        period_u, period_v, period_w = self.periods
        return self.values[((u % period_u) * period_v + v % period_v) * period_w + w % period_w]

    def sample(self, u, v, w):
        u0, v0, w0 = math.floor(u), math.floor(v), math.floor(w)
        su, sv, sw = smooth(u - u0), smooth(v - v0), smooth(w - w0)
        layers = []
        for dw in (0, 1):
            top = lerp(self.value(u0, v0, w0 + dw), self.value(u0 + 1, v0, w0 + dw), su)
            bottom = lerp(self.value(u0, v0 + 1, w0 + dw), self.value(u0 + 1, v0 + 1, w0 + dw), su)
            layers.append(lerp(top, bottom, sv))
        return lerp(layers[0], layers[1], sw)


def load_layout(path):
    with open(path) as layout_file:
        return [tuple(point) for point in json.load(layout_file)]


def normalized_heights(points):
    """0..1 by percentiles: the app's cone mapping leaves a few stray LEDs far below the rest."""
    heights = sorted(y for _, y, _ in points)
    low = heights[int(len(heights) * HEIGHT_PERCENTILE)]
    high = heights[int(len(heights) * (1 - HEIGHT_PERCENTILE)) - 1]
    return [min(1.0, max(0.0, (y - low) / (high - low))) for _, y, _ in points]


def angle_turns(points):
    """Angle around the trunk in turns, 0..1."""
    return [math.atan2(z, x) / (2 * math.pi) + 0.5 for x, _, z in points]


def write_movie(path, frames):
    with open(path, "wb") as movie_file:
        movie_file.write(b"".join(frames))


def cone_radius_by_height(points, heights, bins=10):
    """Mean distance from the trunk by height: where a point on the tree's surface sits."""
    sums, counts = [0.0] * bins, [0] * bins
    for (x, _, z), height in zip(points, heights):
        index = min(bins - 1, int(height * bins))
        sums[index] += math.hypot(x, z)
        counts[index] += 1
    radii = [sums[i] / counts[i] if counts[i] else 0.0 for i in range(bins)]

    def radius_at(height):
        # Linear between band centers: a stepped radius makes moving objects jump at band edges.
        position = min(max(height * bins - 0.5, 0.0), bins - 1.0)
        low = int(position)
        return lerp(radii[low], radii[min(low + 1, bins - 1)], position - low)

    return radius_at
