"""Seamless looping fire for a 3D-mapped Twinkly tree.

Flames are periodic value noise sampled in (angle around trunk, height),
scrolled upward by exactly one noise period per loop so the movie loops cleanly.
"""
import json
import math
import random
import sys

from treelab.tree_kit import normalized_heights

FPS = 15
FRAMES = 120
ANGLE_CELLS = 5
HEIGHT_CELLS_PER_TREE = 3.0
SCROLL_CELLS_PER_LOOP = 12
OCTAVES = 3
SEED = 2026


class PeriodicNoise:
    def __init__(self, period_u, period_v, seed):
        rng = random.Random(seed)
        self.period_u, self.period_v = period_u, period_v
        self.grid = [[rng.random() for _ in range(period_v)] for _ in range(period_u)]

    def sample(self, u, v):
        u0, v0 = math.floor(u), math.floor(v)
        fu, fv = u - u0, v - v0
        su, sv = fu * fu * (3 - 2 * fu), fv * fv * (3 - 2 * fv)
        def value(du, dv):
            return self.grid[(u0 + du) % self.period_u][(v0 + dv) % self.period_v]
        top = value(0, 0) + (value(1, 0) - value(0, 0)) * su
        bottom = value(0, 1) + (value(1, 1) - value(0, 1)) * su
        return top + (bottom - top) * sv


def build_octaves():
    return [PeriodicNoise(ANGLE_CELLS * 2 ** octave, SCROLL_CELLS_PER_LOOP * 2 ** octave, SEED + octave)
            for octave in range(OCTAVES)]


def fbm(octaves, u, v):
    total, weight, norm = 0.0, 1.0, 0.0
    for index, noise in enumerate(octaves):
        scale = 2 ** index
        total += noise.sample(u * scale, v * scale) * weight
        norm += weight
        weight *= 0.5
    return total / norm


PALETTE = [
    (0.00, (0, 0, 0)),
    (0.18, (40, 0, 0)),
    (0.42, (200, 8, 0)),
    (0.65, (255, 45, 0)),
    (0.85, (255, 110, 0)),
    (1.00, (255, 190, 30)),
]


def heat_at(height, noise_value):
    flame = (1.0 - height) ** 0.9 * 1.05 + (noise_value - 0.5) * 2.2 * (0.6 + 0.6 * height) - 0.1
    return min(1.0, max(0.0, flame))


def heat_to_rgb(heat):
    for (low, low_color), (high, high_color) in zip(PALETTE, PALETTE[1:]):
        if heat <= high:
            share = (heat - low) / (high - low)
            return tuple(round(a + (b - a) * share) for a, b in zip(low_color, high_color))
    return PALETTE[-1][1]


def render_frames(points):
    octaves = build_octaves()
    heights = normalized_heights(points)
    angles = [(math.atan2(z, x) / (2 * math.pi) + 0.5) * ANGLE_CELLS for x, _, z in points]
    frames = []
    for frame in range(FRAMES):
        scroll = frame / FRAMES * SCROLL_CELLS_PER_LOOP
        data = bytearray()
        for angle, height in zip(angles, heights):
            noise_value = fbm(octaves, angle, height * HEIGHT_CELLS_PER_TREE - scroll)
            data.extend(heat_to_rgb(heat_at(height, noise_value)))
        frames.append(bytes(data))
    return frames


if __name__ == "__main__":
    points = [tuple(point) for point in json.load(open(sys.argv[1]))]
    frames = render_frames(points)
    open(sys.argv[2], "wb").write(b"".join(frames))
    print(f"frames={len(frames)} bytes={sum(map(len, frames))} fps={FPS}")
