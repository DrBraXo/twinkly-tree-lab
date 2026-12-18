"""Renders an effect spec (effect_spec.normalize) into tree movie frames with tree_kit primitives.

Usage: python3 scene_renderer.py layout.json spec.json out.bin
Shares 0..1 from the spec become physical values only here, inside ranges proven on the tree: objects keep a
solid core bigger than the LED spacing, bands stay over two rows thick, all motion loops in whole periods.
"""
import bisect
import hashlib
import json
import math
import random
import sys

from treelab.engine.effect_spec import total_seconds
from treelab.tree_kit import (Noise3D, angle_turns, circular_turns, cone_radius_by_height, dimmed, glow, gradient, led_value,
                      lerp, lerp_color, load_layout, normalized_heights, on_cone, smoothstep, to_bytes)

FPS = 15
TRANSITION_SECONDS = 4.0
SEAM = 0.22
SEAM_DARKNESS = 0.6

KEEP_WHITE = {"glow": 0.0, "muted": 0.9, "white": 1.0}
PEAK_MAX = 255
BRIGHTNESS_GAMMA = 2.2

TEXTURE_CELLS = (5, 3)
TEXTURE_PERIOD_SECONDS = (16.0, 4.0)
TEXTURE_DEPTH = 0.6
FLOW_CELLS = ((3, 2), (8, 5))
FLOW_CYCLES_PER_MINUTE = (2.0, 14.0)
FLOW_CONTRAST = (0.2, 0.85)
SPIN_TURNS_PER_SECOND = (0.02, 0.15)
SPIN_TILT = (0.0, 0.9)

WALKER_CORE = (0.07, 0.15)
REACH_FACTOR = 2.2
WALKER_TURNS_PER_SECOND = (0.0, 0.1)
WALKER_HEIGHT = (0.1, 0.8)
WALKER_WOBBLE = (0.0, 0.18)
WALKER_WOBBLE_SECONDS = 7.0
TRAIL_SAMPLES = (0, 10)
TRAIL_STEP_SECONDS = 0.12
JUMP_AIR_SECONDS = 2.0
JUMP_PEAK = 0.35
RIPPLE_SECONDS = 1.4
RIPPLE_RISE = 0.5
RIPPLE_HALF_WIDTH = 0.1
RIPPLE_LIGHT = 0.6
PULSE_SECONDS = 2.4
PULSE_DEPTH = 0.6

SPARKLES_PER_SECOND = (2.0, 30.0)
SPARKLE_SECONDS = (0.6, 1.8)
PARTICLES_PER_SECOND = (1.0, 10.0)
PARTICLE_SPEED = (0.1, 0.4)
PARTICLE_CORE = (0.05, 0.1)
PARTICLE_DRIFT_TURNS = 0.04
RING_SPEED = (0.06, 0.25)
RING_CORE = (0.03, 0.07)
RING_EDGE = 0.06
RING_TILT = (0.35, 0.6)
RING_PRECESSION_TURNS = (0.04, 0.1)
BEAM_TURNS_PER_SECOND = (0.02, 0.12)
BEAM_CORE_TURNS = (0.04, 0.14)
BEAM_EDGE_TURNS = 0.08
BEAM_LIGHT = (0.25, 0.8)
TOWER_COUNT = (3, 12)
TOWER_HALF_WIDTH_TURNS = (0.025, 0.04)
TOWER_EDGE_TURNS = 0.015
TOWER_GROW_SECONDS = (5.0, 1.2)
TOWER_STAGGER_SECONDS = 5.0
TOWER_TIP = 0.1
TOWER_BODY = 0.55
WAVE_SPEED = (0.1, 0.35)
WAVE_HALF_WIDTH = (0.08, 0.25)
WAVE_LIGHT = (0.3, 0.9)
WAVE_TRAVEL = 1.5
PLASMA_CYCLES_PER_MINUTE = (1.0, 8.0)
PLASMA_FREQUENCY = (1.2, 4.0)
SOLID_TURNS_PER_MINUTE = (0.5, 6.0)
SOLID_SIZE = (0.45, 1.1)
SOLID_EDGE = 0.08
SOLID_HEIGHT_SPAN = 1.8
SPHERE_PERIOD_SECONDS = (14.0, 4.0)
SPHERE_WIDTH = (0.08, 0.25)
SPHERE_MAX_RADIUS = 2.2
LIGHTNING_PER_SECOND = (0.1, 0.9)
LIGHTNING_SECONDS = 0.7
LIGHTNING_REACH = 0.11
LIGHTNING_STEPS = 9
LIGHTNING_RISE = 0.2
CONTAGION_RISE_SECONDS = 0.25
CONTAGION_SPREAD_SECONDS = (14.0, 3.0)
CONTAGION_NEIGHBOURS = 6
CONTAGION_FLASH_SECONDS = 1.5
CONTAGION_RECOVERED_LIGHT = 0.65
BURSTS_PER_SECOND = (0.2, 2.5)
BURST_REACH = (0.15, 0.3)
BURST_SECONDS = 0.9


def scale(share, value_range):
    return lerp(value_range[0], value_range[1], share)


def hex_to_rgb(value):
    return tuple(int(value[index:index + 2], 16) for index in (1, 3, 5))


def led_palette(palette):
    """Screen colors as LED colors: gamma-decoded, white part dropped for glow, kept for muted worlds and whites."""
    colors = {}
    for name, entry in palette.items():
        srgb = hex_to_rgb(entry["hex"])
        if max(srgb) == 0:
            colors[name] = (0, 0, 0)
            continue
        # Brightness is perceptual: LED output is linear, so a "dark" 0.15 must be a few units, not 15% of 255.
        peak = round(PEAK_MAX * entry["brightness"] ** BRIGHTNESS_GAMMA)
        colors[name] = led_value(srgb, peak, KEEP_WHITE[entry["kind"]]) if peak > 0 else (0, 0, 0)
    return colors


class Tree:
    def __init__(self, points):
        self.heights = normalized_heights(points)
        self.turns = angle_turns(points)
        self.radius_at = cone_radius_by_height(points, self.heights)
        self.positions = [(x, height, z) for (x, _, z), height in zip(points, self.heights)]
        self.by_height = sorted(range(len(points)), key=lambda index: self.heights[index])
        self.sorted_heights = [self.heights[index] for index in self.by_height]

    def near_height(self, height, reach):
        low = bisect.bisect_left(self.sorted_heights, height - reach)
        high = bisect.bisect_right(self.sorted_heights, height + reach)
        return self.by_height[low:high]

    def splat(self, weights, center, reach, core):
        """Max-blends a glowing ball at a 3D point into per-LED weights."""
        for index in self.near_height(center[1], reach):
            distance = math.dist(center, self.positions[index])
            if distance < reach:
                weights[index] = max(weights[index], glow(distance, core, reach))


class Clock:
    def __init__(self, spec):
        self.seconds = total_seconds(spec)
        self.frames = self.seconds * FPS
        self.starts = [sum(scene["seconds"] for scene in spec["scenes"][:index]) for index in range(len(spec["scenes"]))]
        self.shift = 0.0

    def local(self, seconds, start, duration=None):
        """Time since the scene's start, continuous across the loop seam; it wraps in the middle of the gap until
        the scene's next showing (never inside the scene). shift lets a lone scene be drawn as it would continue."""
        raw = (seconds - start) % self.seconds
        if duration is not None and raw > duration + (self.seconds - duration) / 2:
            raw -= self.seconds
        elif duration is None and raw > self.seconds / 2:
            raw -= self.seconds
        return raw + self.shift

    def timeline(self, seconds):
        """(scene, next scene, handover progress) during a handover, else (scene, None, None).
        A lone scene hands over to itself at the loop seam."""
        for index, start in enumerate(self.starts):
            delta = (seconds - start + self.seconds / 2) % self.seconds - self.seconds / 2
            if abs(delta) < TRANSITION_SECONDS / 2:
                return (index - 1) % len(self.starts), index, delta / TRANSITION_SECONDS + 0.5
        return sum(1 for start in self.starts[1:] if seconds >= start), None, None

    def whole_cycles(self, per_second):
        return max(1, round(self.seconds * per_second))


def even_stops(colors):
    if len(colors) == 1:
        return ((0.0, colors[0]), (1.0, colors[0]))
    return tuple((index / (len(colors) - 1), color) for index, color in enumerate(colors))


class GradientBackground:
    def __init__(self, background, tree, clock, colors, rng):
        self.tree = tree
        self.stops = tuple((height, colors[name]) for height, name in background["stops"])
        self.depth = TEXTURE_DEPTH * background["texture"]
        period = scale(background["texture_speed"], TEXTURE_PERIOD_SECONDS)
        self.time_cells = clock.whole_cycles(1 / period)
        self.noise = Noise3D(TEXTURE_CELLS[0], TEXTURE_CELLS[1], self.time_cells, rng)

    def colors(self, seconds, phase):
        result = []
        for turn, height in zip(self.tree.turns, self.tree.heights):
            light = 1.0 - self.depth * self.noise.sample(turn * TEXTURE_CELLS[0], height * TEXTURE_CELLS[1], phase * self.time_cells)
            result.append(dimmed(gradient(self.stops, height), light))
        return result


class FlowBackground:
    """Noise streaming up, down or around, its intensity mapped dark to bright through the colors: fire, water, aurora."""

    def __init__(self, background, tree, clock, colors, rng):
        self.tree = tree
        self.stops = even_stops([colors[name] for name in background["colors"]])
        self.cells_u = round(scale(background["scale"], (FLOW_CELLS[0][0], FLOW_CELLS[1][0])))
        self.cells_v = round(scale(background["scale"], (FLOW_CELLS[0][1], FLOW_CELLS[1][1])))
        self.cycles = clock.whole_cycles(scale(background["speed"], FLOW_CYCLES_PER_MINUTE) / 60)
        self.time_cells = clock.whole_cycles(1 / 8)
        self.direction = background["direction"]
        self.noise = Noise3D(self.cells_u, self.cells_v, self.time_cells, rng)

    def colors(self, seconds, phase):
        shift = phase * self.cycles
        result = []
        for turn, height in zip(self.tree.turns, self.tree.heights):
            u, v = turn * self.cells_u, height * self.cells_v
            if self.direction == "up":
                v -= shift * self.cells_v
            elif self.direction == "down":
                v += shift * self.cells_v
            else:
                u += shift * self.cells_u
            intensity = smoothstep(*FLOW_CONTRAST, self.noise.sample(u, v, phase * self.time_cells))
            result.append(gradient(self.stops, intensity))
        return result


class SpinBackground:
    """Color bands on a tilted plane turning around the trunk; tilted planes read clean, helices turn to confetti."""

    def __init__(self, background, tree, clock, colors, rng):
        self.tree = tree
        names = background["colors"]
        self.stops = even_stops([colors[name] for name in names + names[:1]])
        # Whole turns per loop: a turn rate from seconds would leave a part-turn and the picture jumps at the seam.
        self.turns = clock.whole_cycles(scale(background["speed"], SPIN_TURNS_PER_SECOND)) * (
            1 if background["direction"] == "cw" else -1)
        self.tilt = scale(background["tilt"], SPIN_TILT)
        self.offset = rng.random()

    def colors(self, seconds, phase):
        angle = self.offset + self.turns * phase
        return [gradient(self.stops, (0.5 * math.cos(2 * math.pi * (turn - angle)) + self.tilt * (height - 0.5)) % 1.0)
                for turn, height in zip(self.tree.turns, self.tree.heights)]


class PlasmaBackground:
    """Matt Parker's 3D plasma: interfering sine waves through the tree's volume, colors cycling smoothly."""

    def __init__(self, background, tree, clock, colors, rng):
        self.tree = tree
        names = background["colors"]
        self.stops = even_stops([colors[name] for name in names + names[:1]])
        self.cycles = clock.whole_cycles(scale(background["speed"], PLASMA_CYCLES_PER_MINUTE) / 60)
        self.frequency = scale(background["scale"], PLASMA_FREQUENCY)
        self.offsets = [rng.uniform(0, 2 * math.pi) for _ in range(4)]

    def colors(self, seconds, phase):
        angle = 2 * math.pi * phase * self.cycles
        frequency, offsets = self.frequency, self.offsets
        result = []
        for x, height, z in self.tree.positions:
            value = (math.sin(frequency * x + angle + offsets[0]) + math.sin(frequency * 1.3 * height - angle + offsets[1])
                     + math.sin(frequency * 0.8 * (x + z) + 2 * angle + offsets[2])
                     + math.sin(frequency * math.sqrt(x * x + z * z + (height - 0.5) ** 2) - angle + offsets[3]))
            result.append(gradient(self.stops, (value / 4 + 1) / 2))
        return result


SOLIDS = {
    "tetrahedron": [tuple(-value / math.sqrt(3) for value in vertex) for vertex in
                    ((1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1))],
    "octahedron": [tuple(value / math.sqrt(3) for value in (sx, sy, sz))
                   for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)],
    "cube": [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)],
}
SOLID_FACE_DISTANCE = {"tetrahedron": 1 / 3, "octahedron": 1 / math.sqrt(3), "cube": 0.6}


class SolidBackground:
    """Matt Parker's spinning tetrahedron/octahedron: a solid turning through the tree, inside one color, outside
    another, with a soft edge (a hard one flickers on 11 rows); whole turns per loop."""

    def __init__(self, background, tree, clock, colors, rng):
        self.tree = tree
        self.inside, self.outside = colors[background["colors"][0]], colors[background["colors"][-1]]
        self.normals = SOLIDS[background["shape"]]
        self.distance = SOLID_FACE_DISTANCE[background["shape"]] * scale(background["size"], SOLID_SIZE)
        self.turns = clock.whole_cycles(scale(background["speed"], SOLID_TURNS_PER_MINUTE) / 60)
        self.tilt = rng.uniform(0.3, 0.9)

    def colors(self, seconds, phase):
        angle = 2 * math.pi * phase * self.turns
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        cos_b, sin_b = math.cos(angle * 2 + self.tilt), math.sin(angle * 2 + self.tilt)
        result = []
        for x, height, z in self.tree.positions:
            y = (height - 0.5) * SOLID_HEIGHT_SPAN
            x1, z1 = x * cos_a - z * sin_a, x * sin_a + z * cos_a
            y2, z2 = y * cos_b - z1 * sin_b, y * sin_b + z1 * cos_b
            outside = max(nx * x1 + ny * y2 + nz * z2 for nx, ny, nz in self.normals) - self.distance
            result.append(lerp_color(self.outside, self.inside, 1 - smoothstep(-SOLID_EDGE, SOLID_EDGE, outside)))
        return result


BACKGROUNDS = {"gradient": GradientBackground, "flow": FlowBackground, "spin": SpinBackground,
               "plasma": PlasmaBackground, "solid": SolidBackground}


class Layer:
    def __init__(self, layer, tree, clock, colors, rng, start, seconds):
        self.layer, self.tree, self.clock, self.colors = layer, tree, clock, colors
        self.start, self.duration = start, seconds
        self.setup(rng)

    def setup(self, rng):
        pass

    def local(self, seconds):
        return self.clock.local(seconds, self.start, self.duration)

    def blend(self, base, weights, color):
        return [lerp_color(current, color, weight) if weight > 0 else current for current, weight in zip(base, weights)]


class Walkers(Layer):
    """Figures moving around the cone: hunters, skaters, a ball; optional comet trail, jumps, landing ripples."""

    def setup(self, rng):
        layer = self.layer
        self.core = scale(layer["size"], WALKER_CORE)
        self.reach = self.core * REACH_FACTOR
        direction = 1 if layer["direction"] == "cw" else -1
        self.speed = direction * scale(layer["speed"], WALKER_TURNS_PER_SECOND)
        self.height = scale(layer["height"], WALKER_HEIGHT)
        self.wobble = scale(layer["height_wobble"], WALKER_WOBBLE)
        self.trail = round(scale(layer["trail"], TRAIL_SAMPLES))
        offset = rng.random()
        self.walkers = [(offset + index / layer["count"] + rng.uniform(-0.05, 0.05), rng.random(),
                         self._jump_times(rng)) for index in range(layer["count"])]

    def _jump_times(self, rng):
        jumps = self.layer["jumps"]
        span = self.duration - JUMP_AIR_SECONDS - RIPPLE_SECONDS
        if jumps == 0 or span <= 0:
            return []
        return [span * (index + 0.5) / jumps + rng.uniform(-0.3, 0.3) for index in range(jumps)]

    def position(self, walker, local):
        turn, wobble_phase, jumps = walker
        lift = sum(JUMP_PEAK * math.sin(math.pi * (local - jump) / JUMP_AIR_SECONDS)
                   for jump in jumps if 0 <= local - jump <= JUMP_AIR_SECONDS)
        height = self.height + self.wobble * math.sin(2 * math.pi * (local / WALKER_WOBBLE_SECONDS + wobble_phase)) + lift
        return turn + self.speed * local, height

    def apply(self, base, seconds):
        local = self.local(seconds)
        color = self.colors[self.layer["color"]]
        pulse = 1.0 - self.layer["pulse"] * PULSE_DEPTH * (0.5 - 0.5 * math.cos(2 * math.pi * local / PULSE_SECONDS))
        weights = [0.0] * len(base)
        for walker in self.walkers:
            for sample in range(self.trail + 1):
                turn, height = self.position(walker, local - sample * TRAIL_STEP_SECONDS)
                fade = (1 - sample / (self.trail + 1)) ** 1.5
                center = on_cone(turn, height, self.tree.radius_at)
                for index in self.tree.near_height(height, self.reach):
                    distance = math.dist(center, self.tree.positions[index])
                    if distance < self.reach:
                        weights[index] = max(weights[index], fade * pulse * glow(distance, self.core, self.reach))
        colors = self.blend(base, weights, color)
        return self.ripples(colors, local)

    def ripples(self, base, local):
        name = self.layer["ripple_color"]
        if not name:
            return base
        colors = base
        for _, _, jumps in self.walkers:
            for jump in jumps:
                age = (local - jump - JUMP_AIR_SECONDS) / RIPPLE_SECONDS
                if 0 <= age <= 1:
                    center = self.height + RIPPLE_RISE * age
                    light = RIPPLE_LIGHT * smoothstep(0.0, 0.25, age) * (1 - age) ** 2
                    weights = [light * glow(abs(height - center), 0.0, RIPPLE_HALF_WIDTH) for height in self.tree.heights]
                    colors = self.blend(colors, weights, self.colors[name])
        return colors


class Sparkles(Layer):
    """Single LEDs fading in and out: sequins, stars, fireflies."""

    def setup(self, rng):
        lifetime = scale(self.layer["lifetime"], SPARKLE_SECONDS)
        count = round(scale(self.layer["density"], SPARKLES_PER_SECOND) * self.duration)
        names = self.layer["colors"]
        self.lifetime = lifetime
        self.sparks = [(rng.uniform(-TRANSITION_SECONDS / 2, self.duration), rng.randrange(len(self.tree.heights)),
                        self.colors[rng.choice(names)]) for _ in range(count)]

    def apply(self, base, seconds):
        local = self.local(seconds)
        colors = list(base)
        for begin, index, color in self.sparks:
            age = (local - begin) / self.lifetime
            if 0 <= age <= 1:
                colors[index] = lerp_color(colors[index], color, math.sin(math.pi * age) ** 2)
        return colors


class Particles(Layer):
    """Small glowing balls born off the tree and crossing it: embers and sparks up, snow and rain down."""

    def setup(self, rng):
        self.speed = scale(self.layer["speed"], PARTICLE_SPEED)
        self.core = scale(self.layer["size"], PARTICLE_CORE)
        self.reach = self.core * REACH_FACTOR
        self.rising = self.layer["direction"] == "up"
        travel_seconds = (1 + 2 * self.reach) / self.speed
        count = round(scale(self.layer["density"], PARTICLES_PER_SECOND) * self.duration)
        self.travel_seconds = travel_seconds
        self.particles = [(rng.uniform(-travel_seconds, self.duration), rng.random(),
                           rng.uniform(-PARTICLE_DRIFT_TURNS, PARTICLE_DRIFT_TURNS)) for _ in range(count)]

    def apply(self, base, seconds):
        local = self.local(seconds)
        weights = [0.0] * len(base)
        for begin, turn, drift in self.particles:
            age = local - begin
            if not 0 <= age <= self.travel_seconds:
                continue
            travelled = age * self.speed - self.reach
            height = travelled if self.rising else 1 - travelled
            self.tree.splat(weights, on_cone(turn + drift * age, height, self.tree.radius_at), self.reach, self.core)
        return self.blend(base, weights, self.colors[self.layer["color"]])


class Rings(Layer):
    """Horizontal rings rising or falling, or tilted rings precessing around the trunk."""

    def setup(self, rng):
        self.core = scale(self.layer["width"], RING_CORE)
        self.reach = self.core + RING_EDGE
        self.speed = scale(self.layer["speed"], RING_SPEED)
        count = self.layer["count"]
        self.phases = [index / count for index in range(count)]
        self.tilted = [(rng.uniform(*RING_TILT), rng.random(),
                        scale(self.layer["speed"], RING_PRECESSION_TURNS) * (1 if index % 2 else -1),
                        rng.uniform(0.3, 0.65)) for index in range(count)]

    def apply(self, base, seconds):
        local = self.local(seconds)
        weights = [0.0] * len(base)
        if self.layer["motion"] == "tilt":
            for tilt, azimuth, precession, center in self.tilted:
                direction = 2 * math.pi * (azimuth + precession * local)
                normal = (math.sin(tilt) * math.cos(direction), math.cos(tilt), math.sin(tilt) * math.sin(direction))
                for index, (x, height, z) in enumerate(self.tree.positions):
                    distance = abs(normal[0] * x + normal[1] * (height - center) + normal[2] * z)
                    weights[index] = max(weights[index], glow(distance, self.core, self.reach))
        else:
            span = 1 + 2 * self.reach
            for phase in self.phases:
                travelled = (local * self.speed / span + phase) % 1.0 * span - self.reach
                center = travelled if self.layer["motion"] == "rise" else 1 - travelled
                for index in self.tree.near_height(center, self.reach):
                    weights[index] = max(weights[index], glow(abs(self.tree.heights[index] - center), self.core, self.reach))
        return self.blend(base, weights, self.colors[self.layer["color"]])


class Beam(Layer):
    """A spotlight: a vertical sector of light sweeping around the tree."""

    def setup(self, rng):
        direction = 1 if self.layer["direction"] == "cw" else -1
        self.speed = direction * scale(self.layer["speed"], BEAM_TURNS_PER_SECOND)
        self.core = scale(self.layer["width"], BEAM_CORE_TURNS)
        self.light = scale(self.layer["strength"], BEAM_LIGHT)
        offset = rng.random()
        self.offsets = [offset + index / self.layer["count"] for index in range(self.layer["count"])]

    def apply(self, base, seconds):
        local = self.local(seconds)
        weights = []
        for turn in self.tree.turns:
            weight = max(glow(circular_turns(turn, offset + self.speed * local), self.core, self.core + BEAM_EDGE_TURNS)
                         for offset in self.offsets)
            weights.append(self.light * weight)
        return self.blend(base, weights, self.colors[self.layer["color"]])


class Towers(Layer):
    """Columns growing out of the bottom one after another: a skyline, an equalizer, organ pipes."""

    def setup(self, rng):
        count = round(scale(self.layer["count"] / 8, TOWER_COUNT))
        grow = scale(self.layer["grow"], TOWER_GROW_SECONDS)
        names = self.layer["colors"]
        top = scale(self.layer["height"], (0.4, 1.0))
        self.grow = grow
        self.towers = [((index + rng.uniform(-0.2, 0.2)) / count, rng.uniform(0.6, 1.0) * top,
                        rng.uniform(*TOWER_HALF_WIDTH_TURNS), rng.uniform(0, TOWER_STAGGER_SECONDS),
                        self.colors[names[index % len(names)]]) for index in range(count)]

    def apply(self, base, seconds):
        local = self.local(seconds)
        colors = list(base)
        for index, (turn, height) in enumerate(zip(self.tree.turns, self.tree.heights)):
            for tower_turn, tower_height, half_width, delay, color in self.towers:
                side = 1 - smoothstep(half_width, half_width + TOWER_EDGE_TURNS, circular_turns(turn, tower_turn))
                if side <= 0:
                    continue
                top = tower_height * smoothstep(0.0, self.grow, local - delay)
                body = TOWER_BODY * (1 - smoothstep(top - 0.05, top + 0.05, height))
                tip = glow(abs(height - top), 0.0, TOWER_TIP) * smoothstep(0.0, 0.1, top)
                colors[index] = lerp_color(colors[index], color, side * max(body, tip))
        return colors


class Wave(Layer):
    """A soft band of color travelling up or down through the whole tree, again and again."""

    def setup(self, rng):
        self.speed = scale(self.layer["speed"], WAVE_SPEED)
        self.half_width = scale(self.layer["width"], WAVE_HALF_WIDTH)
        self.light = scale(self.layer["strength"], WAVE_LIGHT)

    def apply(self, base, seconds):
        travelled = (self.local(seconds) * self.speed) % WAVE_TRAVEL - (WAVE_TRAVEL - 1) / 2
        center = travelled if self.layer["direction"] == "up" else 1 - travelled
        weights = [self.light * glow(abs(height - center), 0.0, self.half_width) for height in self.tree.heights]
        return self.blend(base, weights, self.colors[self.layer["color"]])


class Bursts(Layer):
    """Local blooms of light at random spots: gunfire, fireworks, magic; never the whole tree at once."""

    def setup(self, rng):
        self.reach = scale(self.layer["size"], BURST_REACH)
        count = round(scale(self.layer["rate"], BURSTS_PER_SECOND) * self.duration)
        names = self.layer["colors"]
        self.bursts = [(rng.uniform(0, self.duration - BURST_SECONDS), rng.randrange(len(self.tree.positions)),
                        self.colors[rng.choice(names)]) for _ in range(count)]

    def apply(self, base, seconds):
        local = self.local(seconds)
        colors = base
        for begin, index, color in self.bursts:
            age = (local - begin) / BURST_SECONDS
            if 0 <= age <= 1:
                weights = [0.0] * len(base)
                self.tree.splat(weights, self.tree.positions[index], self.reach * (0.6 + 0.4 * age), self.reach * 0.3)
                strength = math.sin(math.pi * age ** 0.6)
                colors = self.blend(colors, [weight * strength for weight in weights], color)
        return colors


class Spheres(Layer):
    """Matt Parker's RGB spheres: shells growing from far points of the tree and shrinking back."""

    def setup(self, rng):
        names = self.layer["colors"]
        self.period = scale(self.layer["speed"], SPHERE_PERIOD_SECONDS)
        self.width = scale(self.layer["width"], SPHERE_WIDTH)
        origins = [self.tree.positions[rng.randrange(len(self.tree.positions))]]
        while len(origins) < self.layer["count"]:
            origins.append(max(self.tree.positions, key=lambda point: min(math.dist(point, origin) for origin in origins)))
        self.spheres = [(origin, self.colors[names[index % len(names)]], rng.random()) for index, origin in enumerate(origins)]

    def apply(self, base, seconds):
        local = self.local(seconds)
        colors = base
        for origin, color, phase in self.spheres:
            radius = SPHERE_MAX_RADIUS * (0.5 - 0.5 * math.cos(2 * math.pi * (local / self.period + phase)))
            weights = [glow(abs(math.dist(origin, position) - radius), 0.0, self.width) for position in self.tree.positions]
            colors = self.blend(colors, weights, color)
        return colors


class Lightning(Layer):
    """Bolts down the tree along a jagged path with a branch; only the path lights, never the whole tree."""

    def setup(self, rng):
        count = round(scale(self.layer["rate"], LIGHTNING_PER_SECOND) * self.duration)
        self.bolts = [(rng.uniform(0, max(0.1, self.duration - LIGHTNING_SECONDS)), self._path(rng)) for _ in range(count)]

    def _path(self, rng):
        turn, points = rng.random(), []
        for step in range(LIGHTNING_STEPS + 1):
            height = 1.0 - step / LIGHTNING_STEPS
            turn += rng.uniform(-0.06, 0.06)
            points.append(on_cone(turn, height, self.tree.radius_at))
        branch_from = rng.randrange(2, LIGHTNING_STEPS - 2)
        branch_turn, branch = turn, []
        for step in range(branch_from, min(LIGHTNING_STEPS, branch_from + 4) + 1):
            branch_turn += rng.choice((-1, 1)) * rng.uniform(0.03, 0.08)
            branch.append(on_cone(branch_turn, 1.0 - step / LIGHTNING_STEPS, self.tree.radius_at))
        samples = []
        for line in (points, branch):
            for first, second in zip(line, line[1:]):
                for part in range(4):
                    share = part / 4
                    samples.append(tuple(a + (b - a) * share for a, b in zip(first, second)))
        return samples

    def apply(self, base, seconds):
        local = self.local(seconds)
        colors = base
        for begin, samples in self.bolts:
            age = (local - begin) / LIGHTNING_SECONDS
            if not 0 <= age <= 1:
                continue
            strength = smoothstep(0.0, LIGHTNING_RISE, age) * (1 - age) ** 2
            weights = [0.0] * len(base)
            for point in samples:
                self.tree.splat(weights, point, LIGHTNING_REACH, LIGHTNING_REACH * 0.35)
            colors = self.blend(colors, [weight * strength for weight in weights], self.colors[self.layer["color"]])
        return colors


class Contagion(Layer):
    """Matt Parker's contagion: color spreading from LED to neighbouring LEDs; each one flashes when reached and
    settles to a 'recovered' color. Arrival times are precomputed (shortest paths with random hops)."""

    def setup(self, rng):
        import heapq
        positions = self.tree.positions
        neighbours = [sorted(range(len(positions)), key=lambda other: math.dist(positions[index], positions[other]))
                      [1:CONTAGION_NEIGHBOURS + 1] for index in range(len(positions))]
        arrival = [math.inf] * len(positions)
        queue = []
        for seed in rng.sample(range(len(positions)), self.layer["count"]):
            arrival[seed] = 0.0
            queue.append((0.0, seed))
        heapq.heapify(queue)
        while queue:
            distance, index = heapq.heappop(queue)
            if distance > arrival[index]:
                continue
            for other in neighbours[index]:
                candidate = distance + math.dist(positions[index], positions[other]) * rng.uniform(0.6, 1.8)
                if candidate < arrival[other]:
                    arrival[other] = candidate
                    heapq.heappush(queue, (candidate, other))
        reached = max(value for value in arrival if value < math.inf) or 1.0
        spread = scale(self.layer["speed"], CONTAGION_SPREAD_SECONDS)
        self.arrival = [value / reached * spread if value < math.inf else math.inf for value in arrival]

    def apply(self, base, seconds):
        local = self.local(seconds)
        infected = self.colors[self.layer["color"]]
        recovered = self.colors[self.layer["recovered_color"] or self.layer["color"]]
        result = []
        for color, arrival in zip(base, self.arrival):
            age = local - arrival
            if age < 0:
                result.append(color)
                continue
            settle = smoothstep(0.0, CONTAGION_FLASH_SECONDS, age)
            target = lerp_color(infected, recovered, settle)
            rise = smoothstep(0.0, CONTAGION_RISE_SECONDS, age)
            result.append(lerp_color(color, target, rise * lerp(1.0, CONTAGION_RECOVERED_LIGHT, settle)))
        return result


LAYERS = {"walkers": Walkers, "sparkles": Sparkles, "particles": Particles, "rings": Rings, "beam": Beam,
          "towers": Towers, "wave": Wave, "bursts": Bursts, "spheres": Spheres, "lightning": Lightning,
          "contagion": Contagion}


class Scene:
    def __init__(self, scene, tree, clock, colors, rng, start):
        self.background = BACKGROUNDS[scene["background"]["type"]](scene["background"], tree, clock, colors, rng)
        self.layers = [LAYERS[layer["type"]](layer, tree, clock, colors, rng, start, scene["seconds"])
                       for layer in scene["layers"]]

    def colors(self, seconds, phase):
        colors = self.background.colors(seconds, phase)
        for layer in self.layers:
            colors = layer.apply(colors, seconds)
        return colors


class Movie:
    def __init__(self, spec, points):
        seed = int(hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:8], 16)
        rng = random.Random(seed)
        self.tree = Tree(points)
        self.clock = Clock(spec)
        colors = led_palette(spec["palette"])
        self.scenes = [Scene(scene, self.tree, self.clock, colors, rng, start)
                       for scene, start in zip(spec["scenes"], self.clock.starts)]

    @property
    def frame_count(self):
        return self.clock.frames

    def frame(self, frame):
        seconds, phase = frame / FPS, frame / self.clock.frames
        scene, next_scene, progress = self.clock.timeline(seconds)
        lone = len(self.scenes) == 1
        if lone and next_scene is not None and seconds < TRANSITION_SECONDS:
            self.clock.shift = self.clock.seconds
        colors = self.scenes[scene].colors(seconds, phase)
        self.clock.shift = 0.0
        if next_scene is not None:
            if lone and seconds > self.clock.seconds - TRANSITION_SECONDS:
                self.clock.shift = -self.clock.seconds
            arriving = self.scenes[next_scene].colors(seconds, phase)
            self.clock.shift = 0.0
            front = lerp(-SEAM, 1 + SEAM, progress)
            colors = [dimmed(lerp_color(leaving, entering, smoothstep(height - SEAM, height + SEAM, front)),
                             1 - SEAM_DARKNESS * glow(abs(height - front), 0.0, SEAM))
                      for leaving, entering, height in zip(colors, arriving, self.tree.heights)]
        return b"".join(to_bytes(color) for color in colors)


def render(spec, points, progress=None):
    movie = Movie(spec, points)
    frames = []
    for frame in range(movie.frame_count):
        frames.append(movie.frame(frame))
        if progress and frame % FPS == 0:
            progress(frame / movie.frame_count)
    return frames


if __name__ == "__main__":
    with open(sys.argv[2]) as spec_file:
        loaded = json.load(spec_file)
    rendered = render(loaded, load_layout(sys.argv[1]))
    with open(sys.argv[3], "wb") as movie_file:
        movie_file.write(b"".join(rendered))
    print(f"frames={len(rendered)} seconds={len(rendered) / FPS}")
