"""Hunt: Showdown on the tree, a 96 s loop of eight scenes telling one hunt.

Bayou by day: hazy sky over canvas and mud, drifting fog, gold gunshot glints.
Dark Sight: the world goes ash grey, bounty hunters burn orange and walk around the tree; each Dark Sight
has its own hunters, sides and timing, the last one has them converge on one spot.
Clue: a blue wash, cold sparks rising in columns that sit on different sides each time.
Blood: banishment red rising from the bottom, a slow low-health heartbeat.
Colors come from reference gameplay screenshots (hunt_palette.py). Each scene hands over with a wipe
rising from the bottom through a dark seam, so orange never blends straight into blue.
"""
import math
import random
import sys

from treelab.effects.hunt_palette import COLORS
from treelab.tree_kit import (Noise1D, Noise3D, angle_turns, circular_turns, cone_radius_by_height, dimmed, fade_through_dark,
                      glow, gradient, lerp, lerp_color, load_layout, normalized_heights, on_cone, smoothstep, to_bytes,
                      write_movie)

FPS = 15
SEED = 1896
SEQUENCE = (
    ("bayou", 11, {}),
    ("dark sight", 13, {"hunters": 2, "converge": False}),
    ("clue", 10, {"columns": 1}),
    ("bayou", 10, {}),
    ("dark sight", 14, {"hunters": 3, "converge": False}),
    ("clue", 11, {"columns": 2}),
    ("dark sight", 13, {"hunters": 3, "converge": True}),
    ("blood", 14, {}),
)
DURATION_SECONDS = sum(seconds for _, seconds, _ in SEQUENCE)
FRAMES = FPS * DURATION_SECONDS
STARTS = tuple(sum(seconds for _, seconds, _ in SEQUENCE[:index]) for index in range(len(SEQUENCE)))
TRANSITION_SECONDS = 3.0
SEAM = 0.2
NOISE_CELL_SECONDS = 4
TIME_CELLS = round(DURATION_SECONDS / NOISE_CELL_SECONDS)

BAYOU_STOPS = ((0.0, COLORS["dark mud"]), (0.3, COLORS["mud"]), (0.55, COLORS["canvas"]),
               (0.8, COLORS["sand"]), (1.0, COLORS["haze"]))
FOG_CELLS = (5, 3, TIME_CELLS)
FOG_MAX = 0.55
SHOTS_PER_SECOND = 0.6
SHOT_SECONDS = 0.8

ASH_LIGHT = (0.8, 1.0)
ASH_CELLS = (4, 3, TIME_CELLS)
HUNTER_HEIGHTS = (0.25, 0.65)
HUNTER_CORE, HUNTER_REACH = 0.07, 0.3
HUNTER_FADE_SECONDS = 1.5
HUNTER_BOB = 0.04
ROAM_TURNS_PER_SECOND = (0.02, 0.035)
LATE_ENTRY_SHARE = 0.3
CONVERGE_SPREAD_TURNS = 0.33
CONVERGE_ARRIVAL_SHARE = 0.75
FLICKER_PER_SECOND = 2
FIRE_STOPS = ((0.0, COLORS["ash"]), (0.3, COLORS["ember"]), (0.6, COLORS["flame"]),
              (0.85, COLORS["amber"]), (1.0, COLORS["core"]))

CLUE_STOPS = ((0.0, COLORS["navy"]), (0.5, COLORS["deep teal"]), (1.0, COLORS["deep teal"]))
COLUMN_CORE, COLUMN_REACH = 0.05, 0.3
COLUMN_GLOW = 0.8
SPARKS_PER_COLUMN = 7
SPARK_RISE_SECONDS = 5.0
SPARK_CORE, SPARK_REACH = 0.08, 0.2

BLOOD_STOPS = ((0.0, COLORS["blood"]), (0.55, COLORS["dried"]), (1.0, COLORS["ash"]))
BLOOD_CELLS = (4, 3, TIME_CELLS)
BLOOD_RISE_SECONDS = 4
BLOOD_LIGHT = (0.55, 1.0)
HEARTBEAT_SECONDS = 1.2
HEARTBEAT_DEPTH = 0.15


def timeline(seconds):
    """(scene, next scene, wipe progress 0..1) during a handover, else (scene, None, None)."""
    for index, start in enumerate(STARTS):
        delta = (seconds - start + DURATION_SECONDS / 2) % DURATION_SECONDS - DURATION_SECONDS / 2
        if abs(delta) < TRANSITION_SECONDS / 2:
            return (index - 1) % len(SEQUENCE), index, delta / TRANSITION_SECONDS + 0.5
    return sum(1 for start in STARTS[1:] if seconds >= start), None, None


class BountyHunter:
    """An orange Dark Sight silhouette walking a stretch around the tree, flickering like fire."""

    def __init__(self, rng, path, window):
        (self.start_turn, self.travel_turns, self.start_height, self.end_height) = path
        (self.appear, self.arrive, self.leave) = window
        self.bob_seconds = rng.uniform(7, 10)
        self.flicker = Noise1D(math.ceil(DURATION_SECONDS * FLICKER_PER_SECOND) + 2, rng)

    def center(self, seconds, radius_at):
        progress = smoothstep(self.appear, self.arrive, seconds)
        turn = self.start_turn + self.travel_turns * progress
        height = lerp(self.start_height, self.end_height, progress)
        height += HUNTER_BOB * math.sin(2 * math.pi * seconds / self.bob_seconds)
        return on_cone(turn, height, radius_at)

    def heat(self, seconds, distance):
        presence = (smoothstep(self.appear, self.appear + HUNTER_FADE_SECONDS, seconds)
                    * (1 - smoothstep(self.leave - HUNTER_FADE_SECONDS, self.leave, seconds)))
        if presence <= 0:
            return 0.0
        flicker = self.flicker.sample(seconds * FLICKER_PER_SECOND)
        reach = HUNTER_REACH * (0.95 + 0.1 * flicker)
        return presence * (0.9 + 0.1 * flicker) * glow(distance, HUNTER_CORE, reach)


def roaming_hunters(rng, count, visible_from, visible_to):
    first_turn, length = rng.random(), visible_to - visible_from
    hunters = []
    for index in range(count):
        appear = visible_from if index == 0 else visible_from + rng.uniform(0, LATE_ENTRY_SHARE) * length
        leave = visible_to if index == 0 else visible_to - rng.uniform(0, LATE_ENTRY_SHARE) * length
        travel = rng.uniform(*ROAM_TURNS_PER_SECOND) * (leave - appear) * rng.choice((-1, 1))
        path = ((first_turn + index / count + rng.uniform(-0.08, 0.08)) % 1.0, travel,
                rng.uniform(*HUNTER_HEIGHTS), rng.uniform(*HUNTER_HEIGHTS))
        hunters.append(BountyHunter(rng, path, (appear, leave, leave)))
    return hunters


def converging_hunters(rng, count, visible_from, visible_to):
    meet_turn, meet_height = rng.random(), rng.uniform(*HUNTER_HEIGHTS)
    arrive = lerp(visible_from, visible_to, CONVERGE_ARRIVAL_SHARE)
    hunters = []
    for index in range(count):
        offset = (index - (count - 1) / 2) * 2 * CONVERGE_SPREAD_TURNS / max(count - 1, 1)
        path = (meet_turn + offset, -offset, rng.uniform(*HUNTER_HEIGHTS), meet_height)
        hunters.append(BountyHunter(rng, path, (visible_from, arrive, visible_to + TRANSITION_SECONDS / 2)))
    return hunters


class Hunt:
    def __init__(self, points):
        rng = random.Random(SEED)
        self.heights = normalized_heights(points)
        self.turns = angle_turns(points)
        self.radius_at = cone_radius_by_height(points, self.heights)
        self.positions = [(x, height, z) for (x, _, z), height in zip(points, self.heights)]
        self.fog = Noise3D(*FOG_CELLS, rng)
        self.ash = Noise3D(*ASH_CELLS, rng)
        self.churn = Noise3D(*BLOOD_CELLS, rng)
        self.renderers = {"bayou": self.bayou, "dark sight": self.dark_sight, "clue": self.clue, "blood": self.blood}
        self.scenes = [self.setup(rng, kind, start, seconds, params)
                       for (kind, seconds, params), start in zip(SEQUENCE, STARTS)]

    def setup(self, rng, kind, start, seconds, params):
        visible_from, visible_to = start - TRANSITION_SECONDS / 2, start + seconds + TRANSITION_SECONDS / 2
        if kind == "bayou":
            shots_from, shots_to = start + TRANSITION_SECONDS / 2, start + seconds - TRANSITION_SECONDS / 2 - SHOT_SECONDS
            count = round(SHOTS_PER_SECOND * seconds)
            return sorted((rng.uniform(shots_from, shots_to), rng.randrange(len(self.heights))) for _ in range(count))
        if kind == "dark sight":
            make = converging_hunters if params["converge"] else roaming_hunters
            return make(rng, params["hunters"], visible_from, visible_to)
        if kind == "clue":
            first = rng.random()
            columns = [(first + index * rng.uniform(0.4, 0.6)) % 1.0 for index in range(params["columns"])]
            return [(column, [rng.random() for _ in range(SPARKS_PER_COLUMN)]) for column in columns]
        return None

    def bayou(self, shots, seconds, phase):
        cells_u, cells_v, cells_w = FOG_CELLS
        colors = []
        for turn, height in zip(self.turns, self.heights):
            fog = smoothstep(0.45, 0.85, self.fog.sample(turn * cells_u, height * cells_v, phase * cells_w))
            colors.append(lerp_color(gradient(BAYOU_STOPS, height), COLORS["haze"], FOG_MAX * fog))
        for start, index in shots:
            age = (seconds - start) / SHOT_SECONDS
            if 0 <= age <= 1:
                colors[index] = lerp_color(colors[index], COLORS["core"], math.sin(math.pi * age) ** 2)
        return colors

    def dark_sight(self, hunters, seconds, phase):
        cells_u, cells_v, cells_w = ASH_CELLS
        centers = [hunter.center(seconds, self.radius_at) for hunter in hunters]
        colors = []
        for turn, height, position in zip(self.turns, self.heights, self.positions):
            light = lerp(*ASH_LIGHT, self.ash.sample(turn * cells_u, height * cells_v, phase * cells_w))
            heat = max(hunter.heat(seconds, math.dist(center, position)) for hunter, center in zip(hunters, centers))
            colors.append(gradient(FIRE_STOPS, heat) if heat > 0 else dimmed(COLORS["ash"], light))
        return colors

    def spark_centers(self, columns, seconds):
        for column, offsets in columns:
            for offset in offsets:
                rise = (seconds / SPARK_RISE_SECONDS + offset) % 1.0
                turn = column + 0.03 * math.sin(2 * math.pi * (seconds / 4 + offset))
                yield on_cone(turn, rise * 1.1 - 0.05, self.radius_at), math.sin(math.pi * rise)

    def clue(self, columns, seconds, phase):
        cells_u, cells_v, cells_w = ASH_CELLS
        sparks = list(self.spark_centers(columns, seconds))
        colors = []
        for turn, height, position in zip(self.turns, self.heights, self.positions):
            arc = min(circular_turns(turn, column) for column, _ in columns) * 2 * math.pi * self.radius_at(height)
            light = lerp(*ASH_LIGHT, self.ash.sample(turn * cells_u, height * cells_v, phase * cells_w))
            color = dimmed(gradient(CLUE_STOPS, height), light)
            color = lerp_color(color, COLORS["clue blue"], COLUMN_GLOW * glow(arc, COLUMN_CORE, COLUMN_REACH))
            spark = max(fade * glow(math.dist(center, position), SPARK_CORE, SPARK_REACH) for center, fade in sparks)
            colors.append(lerp_color(color, COLORS["spark"], spark))
        return colors

    def blood(self, _, seconds, phase):
        cells_u, cells_v, cells_w = BLOOD_CELLS
        rises, beats = DURATION_SECONDS / BLOOD_RISE_SECONDS, round(DURATION_SECONDS / HEARTBEAT_SECONDS)
        heartbeat = 1 - HEARTBEAT_DEPTH * math.sin(math.pi * phase * beats) ** 2
        colors = []
        for turn, height in zip(self.turns, self.heights):
            rising = (height - phase * rises) * cells_v
            light = lerp(*BLOOD_LIGHT, self.churn.sample(turn * cells_u, rising, phase * cells_w))
            colors.append(dimmed(gradient(BLOOD_STOPS, height), light * heartbeat))
        return colors

    def render(self, index, seconds, phase):
        kind = SEQUENCE[index][0]
        return self.renderers[kind](self.scenes[index], seconds, phase)

    def frame(self, frame):
        seconds, phase = frame / FPS, frame / FRAMES
        scene, next_scene, progress = timeline(seconds)
        colors = self.render(scene, seconds, phase)
        if next_scene is not None:
            arriving = self.render(next_scene, seconds, phase)
            front = lerp(-SEAM, 1 + SEAM, progress)
            colors = [fade_through_dark(leaving, entering, smoothstep(height - SEAM, height + SEAM, front))
                      for leaving, entering, height in zip(colors, arriving, self.heights)]
        return b"".join(to_bytes(color) for color in colors)


if __name__ == "__main__":
    hunt = Hunt(load_layout(sys.argv[1]))
    frames = [hunt.frame(frame) for frame in range(FRAMES)]
    write_movie(sys.argv[2], frames)
    print(f"frames={len(frames)} bytes={sum(map(len, frames))} fps={FPS} seconds={DURATION_SECONDS}")
