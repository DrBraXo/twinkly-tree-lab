"""Battlefield 6 mood on the tree, smooth: burning city glow and Vegas neon haze, gunfire sparkles, a jet flight.

Palette: BF6 key art (gold sky (240,192,24)) and the Season 5 Vegas shot: fire orange (194,123,91), amber
(182,145,92), red (188,79,67), neon blue (92,93,198) and violet (128,97,197). Neon is ~3% of that shot;
it gets a much bigger share here, a tree cannot show a 3% accent. Grey from gameplay is left out, on LEDs
it is white. Fire and neon never blend directly (that is grey-white): a dark seam keeps them apart.
Everything is periodic over the loop, events are placed on the loop timeline.
"""
import math
import random
import sys

from treelab.tree_kit import (Noise3D, angle_turns, fade_through_dark, gradient, led_color, lerp, lerp_color,
                      load_layout, normalized_heights, smoothstep, to_bytes, write_movie)

FPS = 15
DURATION_SECONDS = 64
FRAMES = FPS * DURATION_SECONDS
SEED = 2066


GOLD = led_color((240, 192, 24))
AMBER = led_color((182, 145, 92))
ORANGE = led_color((194, 123, 91))
RED = led_color((188, 79, 67))
NEON_BLUE = led_color((92, 93, 198))
NEON_VIOLET = led_color((128, 97, 197))
FIRE_STOPS = [(0.0, RED), (0.35, ORANGE), (0.7, AMBER), (1.0, GOLD)]

FIELD_ANGLE_CELLS = 5
FIELD_HEIGHT_CELLS = 3
FIELD_SCROLL_CELLS = 12
FIELD_MORPH_CELLS = 16
FIELD_TURNS_PER_LOOP = 1
FIRE_HEIGHT_BIAS = 0.3
NEON_UPTO, FIRE_FROM = (0.40, 0.47), (0.53, 0.62)
FIRE_FULL = 0.9
FIRE_FLOOR = 0.65
NEON_LEVEL = (0.45, 0.8)
NEON_HUE_CELLS = (5, 3, 12)

BURSTS_PER_SECOND = 1.5
SHOTS_PER_BURST = (3, 5)
SHOT_GAP_SECONDS = 0.13
SHOT_LIFE_SECONDS = 1.0
SHOT_RADIUS = 0.1
SHOT_SPREAD = 0.16
SHOT_HEIGHT_MAX = 0.75

JET_PASSES_PER_LOOP = 4
JET_CROSS_SECONDS = 3.2
JET_TRAIL_SECONDS = 1.0
JET_TRAIL_SAMPLES = 8
JET_RADIUS = 0.13
JET_HEIGHT = (0.55, 0.72)
JET_CLIMB = 0.2
JET_PATH_RADIUS = 0.9
JET_FORMATION = [(0.0, 0.0, 0.0), (-0.14, -0.06, 0.2), (0.14, -0.06, 0.35)]


def loop_age(frame, birth):
    return (frame - birth) % FRAMES


def scaled(color, weight):
    return tuple(channel * weight for channel in color)


class Battlefield:
    """Fire rising from below and neon haze turning around the trunk, split by a dark seam."""

    def __init__(self, rng):
        self.coarse = Noise3D(FIELD_ANGLE_CELLS, FIELD_SCROLL_CELLS, FIELD_MORPH_CELLS, rng)
        self.medium = Noise3D(FIELD_ANGLE_CELLS * 2, FIELD_SCROLL_CELLS * 2, FIELD_MORPH_CELLS * 2, rng)
        self.neon_hue = Noise3D(*NEON_HUE_CELLS, rng)

    def color(self, turn, height, phase):
        u = turn * FIELD_ANGLE_CELLS + phase * FIELD_ANGLE_CELLS * FIELD_TURNS_PER_LOOP
        v = height * FIELD_HEIGHT_CELLS - phase * FIELD_SCROLL_CELLS
        w = phase * FIELD_MORPH_CELLS
        field = (self.coarse.sample(u, v, w) + 0.5 * self.medium.sample(2 * u, 2 * v, 2 * w)) / 1.5
        field += (0.5 - height) * FIRE_HEIGHT_BIAS
        fire = smoothstep(*FIRE_FROM, field)
        neon = 1 - smoothstep(*NEON_UPTO, field)
        intensity = smoothstep(FIRE_FROM[0], FIRE_FULL, field)
        fire_color = scaled(gradient(FIRE_STOPS, intensity), FIRE_FLOOR + (1 - FIRE_FLOOR) * intensity)
        hue_u, hue_v, hue_w = NEON_HUE_CELLS
        hue = self.neon_hue.sample(turn * hue_u, height * hue_v, phase * hue_w)
        neon_color = scaled(lerp_color(NEON_BLUE, NEON_VIOLET, smoothstep(0.3, 0.7, hue)), lerp(*NEON_LEVEL, hue))
        return tuple(f * fire + n * neon for f, n in zip(fire_color, neon_color))


def make_bursts(rng, positions):
    """Gunfire: short bursts of single-LED sparkles hopping between neighbouring LEDs."""
    candidates = [position for position in positions if position[1] <= SHOT_HEIGHT_MAX]
    shots = []
    for _ in range(round(BURSTS_PER_SECOND * DURATION_SECONDS)):
        birth = rng.randrange(FRAMES)
        center = rng.choice(candidates)
        for shot in range(rng.randint(*SHOTS_PER_BURST)):
            spot = tuple(c + rng.uniform(-SHOT_SPREAD, SHOT_SPREAD) for c in center)
            reach = [(index, 1 - math.dist(spot, position) / SHOT_RADIUS)
                     for index, position in enumerate(positions) if math.dist(spot, position) < SHOT_RADIUS]
            shots.append({"birth": (birth + round(shot * SHOT_GAP_SECONDS * FPS)) % FRAMES, "reach": reach})
    return shots


def make_jet_passes(rng):
    passes = []
    for index in range(JET_PASSES_PER_LOOP):
        heading = rng.uniform(0, 2 * math.pi)
        height = rng.uniform(*JET_HEIGHT)
        start = (JET_PATH_RADIUS * math.cos(heading), height, JET_PATH_RADIUS * math.sin(heading))
        end = (-start[0], height + JET_CLIMB, -start[2])
        side = (-math.sin(heading), 0.0, math.cos(heading))
        passes.append({"birth": index * FRAMES // JET_PASSES_PER_LOOP + rng.randrange(FPS * 4),
                       "start": start, "end": end, "side": side})
    return passes


def jet_points(flight, frame):
    """(position, brightness) samples of every jet head and trail alive at this frame."""
    points = []
    seconds = loop_age(frame, flight["birth"]) / FPS
    for lateral, lift, delay in JET_FORMATION:
        for sample in range(JET_TRAIL_SAMPLES):
            progress = (seconds - delay - sample * JET_TRAIL_SECONDS / JET_TRAIL_SAMPLES) / JET_CROSS_SECONDS
            if not 0.0 <= progress <= 1.0:
                continue
            base = lerp_color(flight["start"], flight["end"], progress)
            position = (base[0] + flight["side"][0] * lateral, base[1] + lift, base[2] + flight["side"][2] * lateral)
            points.append((position, (1 - sample / JET_TRAIL_SAMPLES) ** 1.5))
    return points


def gold_overlay(frame, shots, flights, positions):
    """Per-LED weight of gold from gunfire and jets at this frame."""
    weights = [0.0] * len(positions)
    life = round(SHOT_LIFE_SECONDS * FPS)
    for shot in shots:
        age = loop_age(frame, shot["birth"])
        if age < life:
            envelope = math.sin(math.pi * (age + 1) / (life + 1)) ** 2
            for index, falloff in shot["reach"]:
                weights[index] = max(weights[index], envelope * falloff)
    for flight in flights:
        for jet_position, brightness in jet_points(flight, frame):
            for index, position in enumerate(positions):
                distance = math.dist(jet_position, position)
                if distance < JET_RADIUS:
                    weights[index] = max(weights[index], brightness * (1 - distance / JET_RADIUS))
    return weights


def render_frames(points):
    heights = normalized_heights(points)
    turns = angle_turns(points)
    positions = [(x, height, z) for (x, _, z), height in zip(points, heights)]
    rng = random.Random(SEED)
    battlefield = Battlefield(rng)
    shots = make_bursts(rng, positions)
    flights = make_jet_passes(rng)
    frames = []
    for frame in range(FRAMES):
        phase = frame / FRAMES
        golds = gold_overlay(frame, shots, flights, positions)
        data = bytearray()
        for turn, height, gold in zip(turns, heights, golds):
            color = battlefield.color(turn, height, phase)
            if gold > 0:
                color = fade_through_dark(color, GOLD, gold)
            data.extend(to_bytes(color))
        frames.append(bytes(data))
    return frames


if __name__ == "__main__":
    frames = render_frames(load_layout(sys.argv[1]))
    write_movie(sys.argv[2], frames)
    print(f"frames={len(frames)} bytes={sum(map(len, frames))} fps={FPS} seconds={DURATION_SECONDS}")
