"""Long, smooth, varied looping fire for a 3D-mapped Twinkly tree.

Flames: 3D periodic value noise over (angle around trunk, height, time), scrolled
upward a whole number of noise periods per loop so the movie loops seamlessly.
Variety: gusts (global intensity), sway that grows with height, one slow turn
around the trunk per loop, sparks rising from the flames and occasional violet
tips. The base stays deep red-orange; the palette tops out at orange, no white.
"""
import math
import random
import sys

from treelab.tree_kit import (Noise1D, Noise2D, Noise3D, angle_turns, cone_radius_by_height, lerp, load_layout,
                      normalized_heights, smoothstep, write_movie)
FPS = 15
DURATION_SECONDS = 96
FRAMES = FPS * DURATION_SECONDS
ANGLE_CELLS = 5
HEIGHT_CELLS_PER_TREE = 3
TREE_HEIGHTS_PER_SECOND = 0.25
SCROLL_CELLS = round(TREE_HEIGHTS_PER_SECOND * DURATION_SECONDS * HEIGHT_CELLS_PER_TREE)
MORPH_CELLS = 20
DETAIL_WEIGHT = 0.3
TURNS_PER_LOOP = 1
SWAY_CELLS = 12
SWAY_AMPLITUDE = 0.6
GUST_CELLS = 10
GUST_BASE, GUST_RANGE = 0.82, 0.36
SPARKS_PER_SECOND = 1.9
SPARK_LIFE_SECONDS = (1.9, 3.5)
SPARK_RISE_PER_SECOND = (0.16, 0.28)
SPARK_DRIFT_PER_SECOND = 0.375
SPARK_RADIUS = 0.18
SPARK_COLOR = (255, 120, 20)
SEED = 2027

PALETTE = [
    (0.00, (0, 0, 0)),
    (0.18, (40, 0, 0)),
    (0.42, (200, 8, 0)),
    (0.65, (255, 45, 0)),
    (0.85, (255, 85, 0)),
    (1.00, (255, 125, 5)),
]
BOTTOM_LED_SHARE = 1 / 4
BOTTOM_BLEND = 0.1
BOTTOM_HEAT_CAP = 0.45
BOTTOM_DIM = 0.45
PURPLE_LED_SHARE = 1 / 6
PURPLE_BLEND_BELOW, PURPLE_BLEND_ABOVE = 0.04, 0.08
PURPLE_CELLS = 12
PURPLE_SEED = SEED + 28
PURPLE_THRESHOLD, PURPLE_SPAN = 0.55, 0.25
PURPLE_MAX = 0.85
PURPLE_TINT = (0.45, 0.0, 1.0)


def heat_to_rgb(heat):
    for (low, low_color), (high, high_color) in zip(PALETTE, PALETTE[1:]):
        if heat <= high:
            share = (heat - low) / (high - low)
            return tuple(round(lerp(a, b, share)) for a, b in zip(low_color, high_color))
    return PALETTE[-1][1]


class Zones:
    """Height bands sized by share of LEDs: on a cone the eye judges 'a part of the tree' by lit points, not by height."""

    def __init__(self, heights):
        ordered = sorted(heights)
        self.bottom_full = ordered[round(len(ordered) * BOTTOM_LED_SHARE)]
        self.bottom_top = self.bottom_full + BOTTOM_BLEND
        purple_start = ordered[round(len(ordered) * (1 - PURPLE_LED_SHARE))]
        self.purple_low = purple_start - PURPLE_BLEND_BELOW
        self.purple_high = purple_start + PURPLE_BLEND_ABOVE

    def bottom_weight(self, height):
        return smoothstep(self.bottom_full, self.bottom_top, height)

    def purple_weight(self, height):
        return smoothstep(self.purple_low, self.purple_high, height)


class FireField:
    def __init__(self, rng, zones):
        self.zones = zones
        self.coarse = Noise3D(ANGLE_CELLS, SCROLL_CELLS, MORPH_CELLS, rng)
        self.medium = Noise3D(ANGLE_CELLS * 2, SCROLL_CELLS * 2, MORPH_CELLS * 2, rng)
        self.detail = Noise2D(ANGLE_CELLS * 4, SCROLL_CELLS * 4, rng)
        self.sway = Noise1D(SWAY_CELLS, rng)
        self.gust = Noise1D(GUST_CELLS, rng)

    def heat(self, angle_cells, height, phase):
        sway = (self.sway.sample(phase * SWAY_CELLS) - 0.5) * 2 * SWAY_AMPLITUDE * height
        u = angle_cells + phase * ANGLE_CELLS * TURNS_PER_LOOP + sway
        v = height * HEIGHT_CELLS_PER_TREE - phase * SCROLL_CELLS
        w = phase * MORPH_CELLS
        noise = (self.coarse.sample(u, v, w)
                 + 0.5 * self.medium.sample(2 * u, 2 * v, 2 * w)
                 + DETAIL_WEIGHT * self.detail.sample(4 * u, 4 * v)) / (1.5 + DETAIL_WEIGHT)
        gain = GUST_BASE + GUST_RANGE * self.gust.sample(phase * GUST_CELLS)
        flame = (1.0 - height) ** 0.9 * 1.05 * gain + (noise - 0.5) * 2.2 * (0.6 + 0.6 * height) - 0.1
        bottom_cap = lerp(BOTTOM_HEAT_CAP, 1.0, self.zones.bottom_weight(height))
        return min(bottom_cap, max(0.0, flame))


class PurpleTips:
    """Occasional violet flame tips: episodes in time, patchy around the trunk."""

    def __init__(self, rng, zones):
        self.zones = zones
        self.episodes = Noise1D(PURPLE_CELLS, rng)
        self.patches = Noise2D(ANGLE_CELLS, PURPLE_CELLS * 2, rng)

    def amount(self, angle_cells, height, phase):
        episode = smoothstep(PURPLE_THRESHOLD, PURPLE_THRESHOLD + PURPLE_SPAN, self.episodes.sample(phase * PURPLE_CELLS))
        if episode == 0:
            return 0.0
        patch = 0.3 + 0.7 * self.patches.sample(angle_cells, phase * PURPLE_CELLS * 2)
        return PURPLE_MAX * episode * patch * self.zones.purple_weight(height)


def tint_purple(color, amount):
    brightness = max(color)
    violet = tuple(brightness * channel for channel in PURPLE_TINT)
    return tuple(round(lerp(base, tint, amount)) for base, tint in zip(color, violet))


def make_sparks(rng):
    sparks = []
    for _ in range(round(SPARKS_PER_SECOND * DURATION_SECONDS)):
        sparks.append({
            "birth": rng.randrange(FRAMES),
            "life": round(rng.uniform(*SPARK_LIFE_SECONDS) * FPS),
            "start": rng.uniform(0.45, 0.7),
            "speed": rng.uniform(*SPARK_RISE_PER_SECOND) / FPS,
            "angle": rng.uniform(0, 2 * math.pi),
            "drift": rng.uniform(-SPARK_DRIFT_PER_SECOND, SPARK_DRIFT_PER_SECOND) / FPS,
        })
    return sparks


def spark_glow(frame, sparks, radius_at, positions):
    glow = [0.0] * len(positions)
    for spark in sparks:
        age = (frame - spark["birth"]) % FRAMES
        if age >= spark["life"]:
            continue
        height = spark["start"] + spark["speed"] * age
        if height > 1.0:
            continue
        angle = spark["angle"] + spark["drift"] * age
        radius = radius_at(height)
        center = (radius * math.cos(angle), height, radius * math.sin(angle))
        brightness = 1 - age / spark["life"]
        for index, position in enumerate(positions):
            distance = math.dist(center, position)
            if distance < SPARK_RADIUS:
                glow[index] = max(glow[index], brightness * (1 - distance / SPARK_RADIUS))
    return glow


def render_frames(points):
    heights = normalized_heights(points)
    zones = Zones(heights)
    rng = random.Random(SEED)
    field = FireField(rng, zones)
    sparks = make_sparks(rng)
    purple = PurpleTips(random.Random(PURPLE_SEED), zones)
    radius_at = cone_radius_by_height(points, heights)
    positions = [(x, height, z) for (x, _, z), height in zip(points, heights)]
    angles = [turn * ANGLE_CELLS for turn in angle_turns(points)]
    frames = []
    for frame in range(FRAMES):
        phase = frame / FRAMES
        glow = spark_glow(frame, sparks, radius_at, positions)
        data = bytearray()
        for angle, height, spark in zip(angles, heights, glow):
            color = heat_to_rgb(field.heat(angle, height, phase))
            dim = lerp(BOTTOM_DIM, 1.0, zones.bottom_weight(height))
            color = tuple(round(channel * dim) for channel in color)
            tint = purple.amount(angle, height, phase)
            red, green, blue = tint_purple(color, tint) if tint > 0 else color
            if spark > 0:
                red = max(red, round(SPARK_COLOR[0] * spark))
                green = max(green, round(SPARK_COLOR[1] * spark))
                blue = max(blue, round(SPARK_COLOR[2] * spark))
            data.extend((red, green, blue))
        frames.append(bytes(data))
    return frames


if __name__ == "__main__":
    frames = render_frames(load_layout(sys.argv[1]))
    write_movie(sys.argv[2], frames)
    print(f"frames={len(frames)} bytes={sum(map(len, frames))} fps={FPS} palette_stops={len(PALETTE)}")
