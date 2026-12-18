"""ISU Figure Skating Grand Prix Final, Chongqing 2026, on the tree: a 96 s loop of six scenes.

Neon Chongqing: neon towers grow out of the ice one by one, in the event's pink, blue and lilac.
Pairs: two skaters (ice white and magenta, the logo's pair) circle the tree with comet trails: a lift,
a throw jump, side-by-side jumps.
Spin: bands in the brand colors rotate around the trunk, speed up into a spin and slow out of it.
Quads: an ice-white skater flies around and jumps; every landing sends a ripple up from the ice.
Swirls: the logo's blade traces as tilted rings precessing around the tree, a highlight running along each.
Gala: costume sequins twinkle all over while a spotlight sweeps around.
Palette: gpf_palette.py, measured on the event logo and page. Every scene sits on the same arena (ice at
the bottom, violet above) and hands over with a blend rising from the ice: the colors are neighbours,
so no dark seam is needed.
"""
import math
import random
import sys

from treelab.effects.gpf_palette import COLORS
from treelab.tree_kit import (Noise3D, angle_turns, circular_turns, cone_radius_by_height, dimmed, glow, gradient, lerp,
                      lerp_color, load_layout, normalized_heights, on_cone, smoothstep, to_bytes, write_movie)

FPS = 15
SEED = 2026
SEQUENCE = (("skyline", 12), ("pairs", 20), ("spin", 12), ("quads", 16), ("swirls", 16), ("gala", 20))
DURATION_SECONDS = sum(seconds for _, seconds in SEQUENCE)
FRAMES = FPS * DURATION_SECONDS
STARTS = tuple(sum(seconds for _, seconds in SEQUENCE[:index]) for index in range(len(SEQUENCE)))
TRANSITION_SECONDS = 2.5
SEAM = 0.25
TIME_CELLS = round(DURATION_SECONDS / 4)

ICE_TOP = 0.09
ICE_EDGE = 0.03
ICE_LIGHT = (0.45, 0.8)
SHEEN_CELLS = (8, 2, TIME_CELLS)
SKY_STOPS = ((ICE_TOP, COLORS["indigo"]), (0.6, COLORS["violet"]), (1.0, COLORS["violet"]))
CLOUD_CELLS = (5, 3, TIME_CELLS)
CLOUD_LIGHT = (0.7, 1.0)

TOWER_COUNT = 9
TOWER_HEIGHTS = (0.35, 0.85)
TOWER_HALF_WIDTH_TURNS = (0.02, 0.035)
TOWER_GROW_SECONDS = 3.5
TOWER_STAGGER_SECONDS = 6.0
TOWER_BODY = 0.5
TOWER_TIP = 0.1
TOWER_EDGE = 0.05
TOWER_COLORS = ("neon pink", "neon blue", "magenta", "pale lilac")

SKATER_CORE, SKATER_REACH = 0.1, 0.24
TRAIL_SAMPLES = 14
TRAIL_STEP_SECONDS = 0.12
PAIR_SPEED_TURNS = 0.07
PAIR_HEIGHT = 0.32
PAIR_GAP_TURNS = (0.05, 0.1)
LIFT = (4.0, 3.2, 0.4)
THROW = (10.0, 2.2, 0.28, 0.1)
SIDE_BY_SIDE = (15.0, 1.5, 0.25)

SPIN_TURNS_PER_SECOND = (0.04, 0.2)
SPIN_TILT = 0.6
SPIN_MIX = 0.85
SPIN_STOPS = ((0.0, COLORS["magenta"]), (1 / 3, COLORS["periwinkle"]), (2 / 3, COLORS["neon pink"]),
              (1.0, COLORS["magenta"]))

QUAD_SPEED_TURNS = 0.09
QUAD_HEIGHT = 0.22
QUAD_JUMPS = (2.5, 7.0, 11.5)
QUAD_AIR_SECONDS = 2.2
QUAD_PEAK = 0.45
RIPPLE_SECONDS = 1.4
RIPPLE_RISE = 0.6
RIPPLE_HALF_WIDTH = 0.1
RIPPLE_LIGHT = 0.6

RING_COLORS = ("periwinkle", "magenta", "pale lilac")
RING_TILTS = (0.35, 0.6)
RING_HEIGHTS = (0.35, 0.6)
RING_PRECESSION_TURNS = (0.05, 0.09)
RING_CORE, RING_REACH = 0.04, 0.1
RING_HIGHLIGHT_TURNS = 0.25

SEQUINS_PER_SECOND = 18
SEQUIN_SECONDS = 1.2
SEQUIN_COLORS = ("ice", "magenta", "lavender", "pale lilac")
SPOTLIGHT_TURNS = 0.07
SPOTLIGHT_CORE, SPOTLIGHT_REACH = 0.08, 0.2
SPOTLIGHT_LIGHT = 0.35


def local_seconds(seconds, start):
    """Time since start, wrapped across the loop end: a scene next to the seam sees continuous time."""
    return (seconds - start + DURATION_SECONDS / 2) % DURATION_SECONDS - DURATION_SECONDS / 2


def arc(local, start, duration, peak):
    share = (local - start) / duration
    return peak * math.sin(math.pi * share) if 0 <= share <= 1 else 0.0


def timeline(seconds):
    """(scene, next scene, blend progress 0..1) during a handover, else (scene, None, None)."""
    for index, start in enumerate(STARTS):
        delta = (seconds - start + DURATION_SECONDS / 2) % DURATION_SECONDS - DURATION_SECONDS / 2
        if abs(delta) < TRANSITION_SECONDS / 2:
            return (index - 1) % len(SEQUENCE), index, delta / TRANSITION_SECONDS + 0.5
    return sum(1 for start in STARTS[1:] if seconds >= start), None, None


class Pair:
    """Two skaters side by side: the partner drifts apart and back, gets lifted and thrown."""

    def __init__(self, rng, start):
        self.start = start
        self.turn = rng.random()

    def leader(self, seconds):
        local = local_seconds(seconds, self.start)
        turn = self.turn + PAIR_SPEED_TURNS * local + 0.04 * math.sin(2 * math.pi * local / 5)
        height = PAIR_HEIGHT + 0.1 * math.sin(2 * math.pi * local / 7) + arc(local, *SIDE_BY_SIDE)
        return turn, height

    def partner(self, seconds):
        local = local_seconds(seconds, self.start)
        turn, height = self.leader(seconds)
        gap = lerp(*PAIR_GAP_TURNS, 0.5 + 0.5 * math.sin(2 * math.pi * local / 6))
        throw_start, throw_seconds, throw_peak, throw_turns = THROW
        thrown = smoothstep(throw_start, throw_start + throw_seconds, local)
        back = smoothstep(throw_start + throw_seconds + 0.5, throw_start + throw_seconds + 3.5, local)
        lift_start, lift_seconds, lift_peak = LIFT
        lift = arc(local, lift_start, lift_seconds, 1.0) ** 2 * lift_peak
        return turn + gap + throw_turns * thrown * (1 - back), height + lift + arc(local, throw_start, throw_seconds, throw_peak)


class Quads:
    """A fast skater jumping quads; landing times feed the ripples."""

    def __init__(self, rng, start):
        self.start = start
        self.turn = rng.random()
        self.jumps = [jump + rng.uniform(-0.4, 0.4) for jump in QUAD_JUMPS]

    def skater(self, seconds):
        local = local_seconds(seconds, self.start)
        turn = self.turn + QUAD_SPEED_TURNS * local + 0.05 * math.sin(2 * math.pi * local / 4)
        return turn, QUAD_HEIGHT + sum(arc(local, jump, QUAD_AIR_SECONDS, QUAD_PEAK) for jump in self.jumps)

    def ripple_heights(self, seconds):
        local = local_seconds(seconds, self.start)
        for jump in self.jumps:
            age = (local - jump - QUAD_AIR_SECONDS) / RIPPLE_SECONDS
            if 0 <= age <= 1:
                yield QUAD_HEIGHT + RIPPLE_RISE * age, smoothstep(0.0, 0.25, age) * (1 - age) ** 2


class GrandPrix:
    def __init__(self, points):
        rng = random.Random(SEED)
        self.heights = normalized_heights(points)
        self.turns = angle_turns(points)
        self.radius_at = cone_radius_by_height(points, self.heights)
        self.positions = [(x, height, z) for (x, _, z), height in zip(points, self.heights)]
        self.clouds = Noise3D(*CLOUD_CELLS, rng)
        self.sheen = Noise3D(*SHEEN_CELLS, rng)
        self.renderers = {"skyline": self.skyline, "pairs": self.pairs, "spin": self.spin, "quads": self.quads,
                          "swirls": self.swirls, "gala": self.gala}
        self.scenes = [self.setup(rng, kind, start, seconds) for (kind, seconds), start in zip(SEQUENCE, STARTS)]

    def setup(self, rng, kind, start, seconds):
        if kind == "skyline":
            return [(index / TOWER_COUNT + rng.uniform(-0.03, 0.03), rng.uniform(*TOWER_HEIGHTS),
                     rng.uniform(*TOWER_HALF_WIDTH_TURNS), start + rng.uniform(0, TOWER_STAGGER_SECONDS),
                     COLORS[TOWER_COLORS[index % len(TOWER_COLORS)]]) for index in rng.sample(range(TOWER_COUNT), TOWER_COUNT)]
        if kind == "pairs":
            return Pair(rng, start)
        if kind == "spin":
            return self.spin_angles(rng, start, seconds)
        if kind == "quads":
            return Quads(rng, start)
        if kind == "swirls":
            return [(COLORS[color], rng.uniform(*RING_TILTS), rng.random(),
                     rng.uniform(*RING_PRECESSION_TURNS) * (1 if index % 2 else -1), rng.uniform(*RING_HEIGHTS),
                     rng.random()) for index, color in enumerate(RING_COLORS)]
        count = round(SEQUINS_PER_SECOND * seconds)
        sequins = sorted((rng.uniform(start, start + seconds - SEQUIN_SECONDS), rng.randrange(len(self.heights)),
                          COLORS[rng.choice(SEQUIN_COLORS)]) for _ in range(count))
        return rng.random(), start, sequins

    @staticmethod
    def spin_angles(rng, start, seconds):
        """Rotation angle per frame of the scene window: slow entry, fast centre, slow exit."""
        first, last = start - TRANSITION_SECONDS / 2, start + seconds + TRANSITION_SECONDS / 2
        angles, angle = {}, rng.random()
        for frame in range(math.floor(first * FPS), math.ceil(last * FPS) + 1):
            share = (frame / FPS - first) / (last - first)
            angle += lerp(*SPIN_TURNS_PER_SECOND, math.sin(math.pi * min(max(share, 0.0), 1.0)) ** 2) / FPS
            angles[frame % FRAMES] = angle
        return angles

    def arena(self, phase):
        colors = []
        for turn, height in zip(self.turns, self.heights):
            light = lerp(*CLOUD_LIGHT, self.clouds.sample(turn * CLOUD_CELLS[0], height * CLOUD_CELLS[1], phase * CLOUD_CELLS[2]))
            sky = dimmed(gradient(SKY_STOPS, height), light)
            sheen = lerp(*ICE_LIGHT, self.sheen.sample(turn * SHEEN_CELLS[0], height * SHEEN_CELLS[1], phase * SHEEN_CELLS[2]))
            colors.append(lerp_color(dimmed(COLORS["ice"], sheen), sky, smoothstep(ICE_TOP - ICE_EDGE, ICE_TOP + ICE_EDGE, height)))
        return colors

    def skyline(self, towers, seconds, base):
        colors = list(base)
        for index, (turn, height) in enumerate(zip(self.turns, self.heights)):
            for tower_turn, tower_height, half_width, start, color in towers:
                side = 1 - smoothstep(half_width, half_width + 0.015, circular_turns(turn, tower_turn))
                if side <= 0:
                    continue
                top = tower_height * smoothstep(0.0, TOWER_GROW_SECONDS, local_seconds(seconds, start))
                body = TOWER_BODY * (1 - smoothstep(top - TOWER_EDGE, top + TOWER_EDGE, height))
                tip = glow(abs(height - top), 0.0, TOWER_TIP) * smoothstep(0.0, 0.1, top)
                colors[index] = lerp_color(colors[index], color, side * max(body, tip))
        return colors

    def trail(self, weights, center_at, seconds):
        for sample in range(TRAIL_SAMPLES):
            center = on_cone(*center_at(seconds - sample * TRAIL_STEP_SECONDS), self.radius_at)
            fade = (1 - sample / TRAIL_SAMPLES) ** 1.5
            for index, position in enumerate(self.positions):
                distance = math.dist(center, position)
                if distance < SKATER_REACH:
                    weights[index] = max(weights[index], fade * glow(distance, SKATER_CORE, SKATER_REACH))

    def skaters(self, base, skaters, seconds):
        colors = list(base)
        for center_at, color in skaters:
            weights = [0.0] * len(colors)
            self.trail(weights, center_at, seconds)
            colors = [lerp_color(current, color, weight) for current, weight in zip(colors, weights)]
        return colors

    def pairs(self, pair, seconds, base):
        return self.skaters(base, ((pair.leader, COLORS["ice"]), (pair.partner, COLORS["magenta"])), seconds)

    def spin(self, angles, seconds, base):
        angle = angles.get(round(seconds * FPS) % FRAMES, 0.0)
        colors = []
        for color, turn, height in zip(base, self.turns, self.heights):
            band = (0.5 * math.cos(2 * math.pi * (turn - angle)) + SPIN_TILT * (height - 0.5)) % 1.0
            colors.append(lerp_color(color, gradient(SPIN_STOPS, band), SPIN_MIX))
        return colors

    def quads(self, quads, seconds, base):
        colors = list(base)
        for height_center, light in quads.ripple_heights(seconds):
            colors = [lerp_color(color, COLORS["magenta"], RIPPLE_LIGHT * light * glow(abs(height - height_center), 0.0, RIPPLE_HALF_WIDTH))
                      for color, height in zip(colors, self.heights)]
        return self.skaters(colors, ((quads.skater, COLORS["ice"]),), seconds)

    def swirls(self, rings, seconds, base):
        colors = list(base)
        for color, tilt, azimuth, precession, center_height, highlight in rings:
            direction = 2 * math.pi * (azimuth + precession * seconds)
            normal = (math.sin(tilt) * math.cos(direction), math.cos(tilt), math.sin(tilt) * math.sin(direction))
            running = highlight + RING_HIGHLIGHT_TURNS * seconds
            for index, (x, height, z) in enumerate(self.positions):
                distance = abs(normal[0] * x + normal[1] * (height - center_height) + normal[2] * z)
                ring = glow(distance, RING_CORE, RING_REACH)
                if ring > 0:
                    shine = 0.45 + 0.55 * (0.5 + 0.5 * math.cos(2 * math.pi * (self.turns[index] - running))) ** 2
                    colors[index] = lerp_color(colors[index], color, ring * shine)
        return colors

    def gala(self, state, seconds, base):
        spotlight_turn, start, sequins = state
        beam_turn = spotlight_turn + SPOTLIGHT_TURNS * local_seconds(seconds, start)
        colors = [lerp_color(color, COLORS["pale lilac"],
                             SPOTLIGHT_LIGHT * glow(circular_turns(turn, beam_turn), SPOTLIGHT_CORE, SPOTLIGHT_REACH))
                  for color, turn in zip(base, self.turns)]
        for begin, index, color in sequins:
            age = (seconds - begin) / SEQUIN_SECONDS
            if 0 <= age <= 1:
                colors[index] = lerp_color(colors[index], color, math.sin(math.pi * age) ** 2)
        return colors

    def render(self, index, seconds, base):
        return self.renderers[SEQUENCE[index][0]](self.scenes[index], seconds, base)

    def frame(self, frame):
        seconds, phase = frame / FPS, frame / FRAMES
        base = self.arena(phase)
        scene, next_scene, progress = timeline(seconds)
        colors = self.render(scene, seconds, base)
        if next_scene is not None:
            arriving = self.render(next_scene, seconds, base)
            front = lerp(-SEAM, 1 + SEAM, progress)
            colors = [lerp_color(leaving, entering, smoothstep(height - SEAM, height + SEAM, front))
                      for leaving, entering, height in zip(colors, arriving, self.heights)]
        return b"".join(to_bytes(color) for color in colors)


if __name__ == "__main__":
    grand_prix = GrandPrix(load_layout(sys.argv[1]))
    frames = [grand_prix.frame(frame) for frame in range(FRAMES)]
    write_movie(sys.argv[2], frames)
    print(f"frames={len(frames)} bytes={sum(map(len, frames))} fps={FPS} seconds={DURATION_SECONDS}")
