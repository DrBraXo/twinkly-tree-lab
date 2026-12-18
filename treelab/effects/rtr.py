"""Rise to Ruins on the tree: the game's world as a pixel map through a summer day, a night attack and a winter.

The base is a pixel map of the game's forest map set, one LED per pixel: green grass with pixel texture, dark
forest, lavender-grey mountains with dark outlines and snow caps, a little water with bright shallows, two villages.
Summer day: cloud shadows drift over the map and the water glints.
Corruption: dead land creeps over grass and forest pixel by pixel, its crystals glinting magenta.
Night: the map sinks into teal moonlight and the villages light up; monsters in the game's danger red crawl out
of the corruption towards the near village, tower arrows bring them down and each death sends essence home.
Purification: at dawn an essence wave spreads from the village and turns the dead land green again.
Winter: snow falls and frost settles pixel by pixel; the winter night is quiet, ghosts rise between the lights.
Spring: rain melts the frost back into the summer map the loop starts from.
Palette: rtr_palette.py, measured on the Steam store screenshots and the game's tip clips.
"""
import collections
import math
import random
import sys

from treelab.effects.rtr_palette import COLORS
from treelab.tree_kit import (Noise1D, Noise3D, angle_turns, cone_radius_by_height, dimmed, glow, lerp, lerp_color,
                      load_layout, normalized_heights, on_cone, smooth, smoothstep, to_bytes, write_movie)

FPS = 15
SEED = 328080
DURATION_SECONDS = 96
FRAMES = FPS * DURATION_SECONDS
TIME_CELLS = round(DURATION_SECONDS / 4)
PIXEL_FADE_SECONDS = 0.5
PIXEL_JITTER_SECONDS = 0.6

FIELD_CELLS = (24, 24, 24)
FIELD_OFFSET = 2.0
ELEVATION_SCALES = ((2.4, 0.65), (5.0, 0.35))
VEGETATION_SCALES = ((3.0, 0.7), (6.5, 0.3))
WATER_SHARE = 0.09
DEEP_WATER_SHARE = 0.03
MOUNTAIN_SHARE = 0.2
SNOW_CAP_SHARE = 0.04
FOREST_SHARE_OF_LAND = 0.38
NEIGHBOURS = 5
OUTLINE_NEIGHBOURS = 2
GRASS_TEXTURE = (("grass", 0.62), ("grass shade", 0.2), ("grass deep", 0.1), ("grass light", 0.08))
FOREST_TEXTURE = (("canopy", 0.5), ("forest", 0.32), ("forest shadow", 0.18))
ROCK_BANDS = ("rock", "rock face", "rock light")
VILLAGES = ((0.22, 0.5), (0.72, 0.4))
VILLAGE_TEXTURE = ("wall", "roof", "roof", "wall", "roof")

NIGHTS = ((24.0, 28.0, 44.0, 48.0), (69.0, 72.0, 82.0, 85.0))
NIGHT_DIM = 0.15
LAMP_REACH = (0.15, 0.55)
LAMP_TINT = 0.35
LAMP_LIGHT = 0.85
WINDOW_CELLS = 48
WINDOW_FLICKER = (0.55, 1.0)

CLOUD_CELLS = (5, 3, TIME_CELLS)
CLOUD_COVER = (0.55, 0.75)
CLOUD_SHADE = 0.55

GLINTS_PER_SECOND = 2.0
GLINT_SECONDS = 0.8
GLINT_LIGHT = 0.75
GLINT_NIGHT = 0.3

CORRUPTIBLE = ("grass", "forest")
CORRUPTION_OFFSET = (0.24, -0.2)
CORRUPTION_CREEP = (14.0, 25.0)
CORRUPTION_REACH = 0.7
CORRUPTION_RAGGED = 0.3
CORRUPTION_CELLS = 4.0
DEAD_TEXTURE = (("dead land", 0.7), ("dead earth", 0.3))
CRYSTAL_SHARE = 0.25
CRYSTAL_PULSE_SECONDS = 1.8
CRYSTAL_GLOW = (0.35, 1.0)
CRYSTAL_DAY = 0.5
PURIFY = (47.5, 55.0)
PURIFY_FLASH_SECONDS = 1.4
PURIFY_LIGHT = 0.85

MONSTER_COUNT = 10
MONSTER_SPAWNS = (29.0, 34.5)
MONSTER_SPAWN_TURNS = (0.14, 0.32)
MONSTER_TURNS_PER_SECOND = (0.02, 0.03)
MONSTER_KILL_TURNS = 0.1
MONSTER_KILL_HEIGHT = 0.5
MONSTER_MIN_PATH_TURNS = 0.03
MONSTER_LAST_DEATH = 43.0
MONSTER_FADE_SECONDS = 0.6
MONSTER_WOBBLE = (0.015, 1.3)
MONSTER_CORE, MONSTER_REACH = 0.03, 0.11
DEATH_FLASH_SECONDS = 0.6
DEATH_CROSSFADE_SECONDS = 0.25
DEATH_FLASH_LIGHT = 0.8
ARROW_SECONDS = 1.1
ARROW_CORE, ARROW_REACH = 0.03, 0.13
ESSENCE_SECONDS = 1.8
ESSENCE_ARC = 0.08
ESSENCE_CORE, ESSENCE_REACH = 0.03, 0.12
TAIL_SAMPLES = 4
TAIL_STEP_SECONDS = 0.06
TAIL_FADE_SECONDS = 0.2
ESSENCE_FADE_SECONDS = 0.5

SNOWFALL = (55.0, 86.0)
SNOWFALL_RAMP = 3.0
FROST = (56.0, 66.0)
FROST_STRENGTH = {"grass": 0.55, "forest": 0.35, "mountain": 0.7, "water": 0.6, "village": 0.3}
FLAKES_PER_SECOND = 3.2
FLAKE_FALL_PER_SECOND = (0.11, 0.17)
FLAKE_TOP, FLAKE_BOTTOM = 1.15, -0.15
FLAKE_SWAY = (0.015, 3.0)
FLAKE_CORE, FLAKE_REACH = 0.025, 0.1
FLAKE_LIGHT = 0.85
FLAKE_NIGHT = 0.45
GHOST_COUNT = 4
GHOST_BIRTHS = (72.3, 75.8)
GHOST_SECONDS = 6.0
GHOST_HEIGHTS = (0.15, 0.5)
GHOST_RISE = 0.3
GHOST_SWAY = (0.03, 4.0)
GHOST_CORE, GHOST_REACH = 0.04, 0.14
GHOST_LIGHT = 0.6

RAIN = (84.5, 95.0)
RAIN_RAMP = 1.5
MELT = (86.0, 93.5)
RAIN_OVERCAST = 0.8
DROPS_PER_SECOND = 6
DROP_FALL_PER_SECOND = 0.32
DROP_TOP, DROP_BOTTOM = 1.15, -0.25
DROP_TAIL = (4, 0.035)
DROP_CORE, DROP_REACH = 0.03, 0.1
RAIN_LIGHT = 0.6

Village = collections.namedtuple("Village", "pixels center turn height")


def quantile(ranked, share):
    return ranked[min(len(ranked) - 1, int(share * len(ranked)))]


def weighted_choice(rng, options):
    names, weights = zip(*options)
    return rng.choices(names, weights)[0]


def added(color_a, color_b):
    return tuple(a + b for a, b in zip(color_a, color_b))


def pulse(share):
    """A soft blink over share 0..1: dark at both ends, full in the middle."""
    return math.sin(math.pi * share) ** 2 if 0.0 <= share <= 1.0 else 0.0


def window(seconds, start, end, ramp):
    """1 between start and end, with smooth ramps of length ramp inside both ends."""
    return smoothstep(start, start + ramp, seconds) * (1 - smoothstep(end - ramp, end, seconds))


def pixel_state(seconds, onset, offset):
    """A pixel switching to another state at onset and back at offset, each over PIXEL_FADE_SECONDS."""
    return (smoothstep(onset, onset + PIXEL_FADE_SECONDS, seconds)
            * (1 - smoothstep(offset, offset + PIXEL_FADE_SECONDS, seconds)))


def turn_delta(target, origin):
    """Signed angle from origin to target in turns, the short way round."""
    return (target - origin + 0.5) % 1.0 - 0.5


def daylight(seconds):
    light = 1.0
    for dusk, dark, dawn, day in NIGHTS:
        light = min(light, 1 - smoothstep(dusk, dark, seconds) + smoothstep(dawn, day, seconds))
    return light


def trail(where, seconds, span, color, core, reach, fade_seconds=TAIL_FADE_SECONDS):
    """Sparks of a moving object and its fading tail of earlier positions, alive within span (begin, end)."""
    begin, end = span
    for sample in range(TAIL_SAMPLES):
        moment = seconds - sample * TAIL_STEP_SECONDS
        if begin <= moment < end:
            turn, height = where(moment)
            fade = smoothstep(begin, begin + fade_seconds, moment) * (1 - smoothstep(end - fade_seconds, end, moment))
            light = (1 - sample / TAIL_SAMPLES) ** 1.5 * fade
            yield turn, height, color, core, reach, light


class PixelMap:
    """The game's forest map set as pixels: a biome and a palette color per LED, two villages on the grass."""

    def __init__(self, positions, radius_at, rng):
        self.positions = positions
        self.neighbours = [sorted(range(len(positions)), key=lambda other: math.dist(position, positions[other]))
                           [1:NEIGHBOURS + 1] for position in positions]
        self.elevation = self.field(ELEVATION_SCALES, rng)
        ranked = sorted(self.elevation)
        self.deep_line, self.water_line = quantile(ranked, DEEP_WATER_SHARE), quantile(ranked, WATER_SHARE)
        self.tree_line, self.snow_line = quantile(ranked, 1 - MOUNTAIN_SHARE), quantile(ranked, 1 - SNOW_CAP_SHARE)
        terrain = self.terrain(self.field(VEGETATION_SCALES, rng))
        self.villages = [self.found_village(terrain, turn, height, radius_at) for turn, height in VILLAGES]
        houses = {pixel: name for village in self.villages for pixel, name in zip(village.pixels, VILLAGE_TEXTURE)}
        self.biomes = ["village" if index in houses else biome for index, biome in enumerate(terrain)]
        self.colors = [COLORS[houses[index]] if index in houses else self.pixel_color(index, rng)
                       for index in range(len(positions))]

    def field(self, octaves, rng):
        noises = [(Noise3D(*FIELD_CELLS, rng), scale, weight) for scale, weight in octaves]
        return [sum(weight * noise.sample((x + FIELD_OFFSET) * scale, height * scale, (z + FIELD_OFFSET) * scale)
                    for noise, scale, weight in noises) for x, height, z in self.positions]

    def terrain(self, vegetation):
        land = [index for index, value in enumerate(self.elevation) if self.water_line <= value < self.tree_line]
        forest_line = quantile(sorted(vegetation[index] for index in land), 1 - FOREST_SHARE_OF_LAND)
        biomes = []
        for value, green in zip(self.elevation, vegetation):
            if value < self.water_line:
                biomes.append("water")
            elif value >= self.tree_line:
                biomes.append("mountain")
            else:
                biomes.append("forest" if green >= forest_line else "grass")
        return biomes

    def found_village(self, terrain, turn, height, radius_at):
        center = on_cone(turn, height, radius_at)
        grass = sorted((index for index, biome in enumerate(terrain) if biome == "grass"),
                       key=lambda index: math.dist(center, self.positions[index]))
        return Village(tuple(grass[:len(VILLAGE_TEXTURE)]), center, turn, height)

    def pixel_color(self, index, rng):
        biome = self.biomes[index]
        if biome == "grass":
            return COLORS[weighted_choice(rng, GRASS_TEXTURE)]
        if biome == "forest":
            return COLORS[weighted_choice(rng, FOREST_TEXTURE)]
        if biome == "water":
            return COLORS[self.water_band(index)]
        return COLORS[self.rock_band(index)]

    def water_band(self, index):
        if any(self.biomes[other] != "water" for other in self.neighbours[index]):
            return "shallows"
        return "deep water" if self.elevation[index] < self.deep_line else "water"

    def rock_band(self, index):
        if sum(self.biomes[other] != "mountain" for other in self.neighbours[index]) >= OUTLINE_NEIGHBOURS:
            return "rock outline"
        if self.elevation[index] >= self.snow_line:
            return "snow cap"
        share = (self.elevation[index] - self.tree_line) / (self.snow_line - self.tree_line)
        return ROCK_BANDS[min(len(ROCK_BANDS) - 1, int(share * len(ROCK_BANDS)))]


class Corruption:
    """Dead land creeping over grass and forest from its source; at dawn an essence wave from the village heals it."""

    def __init__(self, positions, biomes, source, village, rng):
        ragged = Noise3D(*FIELD_CELLS, rng)
        self.onsets, self.dead_colors, self.crystal_phases = {}, {}, {}
        for index, (position, biome) in enumerate(zip(positions, biomes)):
            if biome not in CORRUPTIBLE:
                continue
            x, height, z = position
            edge = ragged.sample((x + FIELD_OFFSET) * CORRUPTION_CELLS, height * CORRUPTION_CELLS,
                                 (z + FIELD_OFFSET) * CORRUPTION_CELLS)
            distance = math.dist(position, source) + CORRUPTION_RAGGED * (edge - 0.5)
            if distance >= CORRUPTION_REACH:
                continue
            self.onsets[index] = (lerp(*CORRUPTION_CREEP, max(distance, 0.0) / CORRUPTION_REACH)
                                  + rng.uniform(-PIXEL_JITTER_SECONDS, PIXEL_JITTER_SECONDS))
            self.dead_colors[index] = COLORS[weighted_choice(rng, DEAD_TEXTURE)]
            if rng.random() < CRYSTAL_SHARE:
                self.crystal_phases[index] = rng.random()
        farthest = max(math.dist(positions[index], village.center) for index in self.onsets)
        self.restores = {index: lerp(*PURIFY, math.dist(positions[index], village.center) / farthest)
                         + rng.uniform(-PIXEL_JITTER_SECONDS, PIXEL_JITTER_SECONDS) for index in self.onsets}

    def amount(self, index, seconds):
        onset = self.onsets.get(index)
        return 0.0 if onset is None else pixel_state(seconds, onset, self.restores[index])

    def flash(self, index, seconds):
        restore = self.restores.get(index)
        return 0.0 if restore is None else pulse((seconds - restore) / PURIFY_FLASH_SECONDS + 0.5)

    def crystal(self, index, seconds, light):
        phase = self.crystal_phases.get(index)
        if phase is None:
            return 0.0
        shimmer = lerp(*CRYSTAL_GLOW, 0.5 + 0.5 * math.sin(2 * math.pi * (seconds / CRYSTAL_PULSE_SECONDS + phase)))
        return self.amount(index, seconds) * shimmer * lerp(1.0, CRYSTAL_DAY, light)


class Monster:
    """Crawls out of the corruption towards the village until a tower arrow kills it; its essence flies home."""

    def __init__(self, spawn, spawn_time, village, rng):
        self.start, self.spawn_time, self.village = spawn, spawn_time, village
        offset = turn_delta(spawn[0], village[0])
        self.end = (village[0] + math.copysign(MONSTER_KILL_TURNS, offset),
                    lerp(village[1], spawn[1], MONSTER_KILL_HEIGHT))
        path_turns = max(abs(offset) - MONSTER_KILL_TURNS, MONSTER_MIN_PATH_TURNS)
        self.walk_seconds = path_turns / rng.uniform(*MONSTER_TURNS_PER_SECOND)
        self.death = min(spawn_time + self.walk_seconds, MONSTER_LAST_DEATH)
        self.wobble_phase = rng.random()

    def where(self, seconds):
        share = min(max((seconds - self.spawn_time) / self.walk_seconds, 0.0), 1.0)
        amplitude, period = MONSTER_WOBBLE
        wobble = amplitude * math.sin(2 * math.pi * (seconds / period + self.wobble_phase))
        return (self.start[0] + share * turn_delta(self.end[0], self.start[0]),
                lerp(self.start[1], self.end[1], share) + wobble)

    def arrow(self, seconds):
        kill = self.where(self.death)
        share = (seconds - self.death) / ARROW_SECONDS + 1
        return self.village[0] + share * turn_delta(kill[0], self.village[0]), lerp(self.village[1], kill[1], share)

    def essence(self, seconds):
        kill = self.where(self.death)
        share = smooth(min(max((seconds - self.death - DEATH_CROSSFADE_SECONDS) / ESSENCE_SECONDS, 0.0), 1.0))
        return (kill[0] + share * turn_delta(self.village[0], kill[0]),
                lerp(kill[1], self.village[1], share) + ESSENCE_ARC * math.sin(math.pi * share))

    def sparks(self, seconds):
        # The hit crossfades the monster into a flash: a red pixel turning amber in one frame reads as a glitch.
        dying = smoothstep(self.death, self.death + DEATH_CROSSFADE_SECONDS, seconds)
        if self.spawn_time <= seconds < self.death + DEATH_CROSSFADE_SECONDS:
            turn, height = self.where(min(seconds, self.death))
            appear = smoothstep(self.spawn_time, self.spawn_time + MONSTER_FADE_SECONDS, seconds)
            yield turn, height, COLORS["monster"], MONSTER_CORE, MONSTER_REACH, appear * (1 - dying)
        if self.death <= seconds < self.death + DEATH_FLASH_SECONDS:
            turn, height = self.where(self.death)
            fading = 1 - smoothstep(self.death + DEATH_CROSSFADE_SECONDS, self.death + DEATH_FLASH_SECONDS, seconds)
            yield turn, height, COLORS["arrow"], MONSTER_CORE, MONSTER_REACH, DEATH_FLASH_LIGHT * dying * fading
        yield from trail(self.arrow, seconds, (self.death - ARROW_SECONDS, self.death), COLORS["arrow"],
                         ARROW_CORE, ARROW_REACH)
        released = self.death + DEATH_CROSSFADE_SECONDS
        yield from trail(self.essence, seconds, (released, released + ESSENCE_SECONDS), COLORS["essence"],
                         ESSENCE_CORE, ESSENCE_REACH, ESSENCE_FADE_SECONDS)


class Winter:
    """Frost settling and melting pixel by pixel, snowflakes, and the quiet winter night's ghosts."""

    def __init__(self, biomes, rng):
        self.onsets = [rng.uniform(*FROST) for _ in biomes]
        self.melts = [rng.uniform(*MELT) for _ in biomes]
        self.colors = [COLORS["ice" if biome == "water" else "snow"] for biome in biomes]
        self.strengths = [FROST_STRENGTH[biome] for biome in biomes]
        flake_life = (FLAKE_TOP - FLAKE_BOTTOM) / FLAKE_FALL_PER_SECOND[0]
        count = round(FLAKES_PER_SECOND * (SNOWFALL[1] - SNOWFALL[0] + flake_life))
        self.flakes = [(rng.uniform(SNOWFALL[0] - flake_life, SNOWFALL[1]), rng.random(),
                        rng.uniform(*FLAKE_FALL_PER_SECOND), rng.random()) for _ in range(count)]
        self.ghosts = [(lerp(*GHOST_BIRTHS, (index + rng.random()) / GHOST_COUNT), rng.random(),
                        rng.uniform(*GHOST_HEIGHTS), rng.random()) for index in range(GHOST_COUNT)]

    def frost(self, index, seconds):
        return self.strengths[index] * pixel_state(seconds, self.onsets[index], self.melts[index])

    def sparks(self, seconds, light):
        snowfall = window(seconds, *SNOWFALL, SNOWFALL_RAMP) * lerp(FLAKE_NIGHT, 1.0, light)
        if snowfall > 0:
            amplitude, period = FLAKE_SWAY
            for birth, turn, speed, phase in self.flakes:
                age = seconds - birth
                height = FLAKE_TOP - speed * age
                if age >= 0 and height > FLAKE_BOTTOM:
                    sway = amplitude * math.sin(2 * math.pi * (age / period + phase))
                    yield turn + sway, height, COLORS["snow"], FLAKE_CORE, FLAKE_REACH, FLAKE_LIGHT * snowfall
        amplitude, period = GHOST_SWAY
        for birth, turn, height, phase in self.ghosts:
            age = (seconds - birth) / GHOST_SECONDS
            if 0 <= age <= 1:
                sway = amplitude * math.sin(2 * math.pi * (seconds / period + phase))
                light = GHOST_LIGHT * pulse(age)
                yield turn + sway, height + GHOST_RISE * age, COLORS["snow"], GHOST_CORE, GHOST_REACH, light


class Spring:
    """Rain streaks that come with the thaw."""

    def __init__(self, rng):
        drop_life = (DROP_TOP - DROP_BOTTOM) / DROP_FALL_PER_SECOND
        count = round(DROPS_PER_SECOND * (RAIN[1] - RAIN[0] + drop_life))
        self.drops = [(rng.uniform(RAIN[0] - drop_life, RAIN[1]), rng.random()) for _ in range(count)]

    def sparks(self, seconds):
        rain = window(seconds, *RAIN, RAIN_RAMP)
        if rain <= 0:
            return
        tail_samples, tail_step = DROP_TAIL
        for birth, turn in self.drops:
            head = DROP_TOP - DROP_FALL_PER_SECOND * (seconds - birth)
            if seconds >= birth and head > DROP_BOTTOM:
                for sample in range(tail_samples):
                    light = RAIN_LIGHT * rain * (1 - sample / tail_samples)
                    yield turn, head + sample * tail_step, COLORS["rain"], DROP_CORE, DROP_REACH, light


class RiseToRuins:
    def __init__(self, points):
        rng = random.Random(SEED)
        self.heights = normalized_heights(points)
        self.turns = angle_turns(points)
        self.radius_at = cone_radius_by_height(points, self.heights)
        self.positions = [(x, height, z) for (x, _, z), height in zip(points, self.heights)]
        self.map = PixelMap(self.positions, self.radius_at, rng)
        home = self.map.villages[0]
        source = on_cone(home.turn + CORRUPTION_OFFSET[0], max(0.0, home.height + CORRUPTION_OFFSET[1]), self.radius_at)
        self.corruption = Corruption(self.positions, self.map.biomes, source, home, rng)
        self.monsters = self.muster(home, rng)
        self.winter = Winter(self.map.biomes, rng)
        self.spring = Spring(rng)
        self.clouds = Noise3D(*CLOUD_CELLS, rng)
        self.pools = [max(glow(math.dist(position, village.center), *LAMP_REACH) for village in self.map.villages)
                      for position in self.positions]
        self.glints = self.scatter_glints(rng)
        self.windows = {pixel: Noise1D(WINDOW_CELLS, rng) for village in self.map.villages for pixel in village.pixels}

    def muster(self, home, rng):
        corrupted = list(self.corruption.onsets)
        near = [index for index in corrupted
                if MONSTER_SPAWN_TURNS[0] <= abs(turn_delta(self.turns[index], home.turn)) <= MONSTER_SPAWN_TURNS[1]]
        village = (home.turn, home.height)
        return [Monster((self.turns[index], self.heights[index]), rng.uniform(*MONSTER_SPAWNS), village, rng)
                for index in rng.choices(near or corrupted, k=MONSTER_COUNT)]

    def scatter_glints(self, rng):
        water = [index for index, biome in enumerate(self.map.biomes) if biome == "water"]
        glints = collections.defaultdict(list)
        for _ in range(round(GLINTS_PER_SECOND * DURATION_SECONDS)):
            glints[rng.choice(water)].append(rng.uniform(0, DURATION_SECONDS))
        return dict(glints)

    def land(self, index, seconds):
        color = self.map.colors[index]
        frost = self.winter.frost(index, seconds)
        if frost:
            color = lerp_color(color, self.winter.colors[index], frost)
        dead = self.corruption.amount(index, seconds)
        if dead:
            color = lerp_color(color, self.corruption.dead_colors[index], dead)
        return color

    def lit(self, index, seconds, phase, light, overcast):
        land = self.land(index, seconds)
        moonlit = added(dimmed(land, NIGHT_DIM), COLORS["moonlight"])
        lamplit = dimmed(lerp_color(land, COLORS["lamp glow"], LAMP_TINT), LAMP_LIGHT)
        night = lerp_color(moonlit, lamplit, self.pools[index])
        if light <= 0:
            return night
        cover = self.clouds.sample((self.turns[index] - phase) * CLOUD_CELLS[0], self.heights[index] * CLOUD_CELLS[1],
                                   phase * CLOUD_CELLS[2])
        day = dimmed(land, lerp(1.0, CLOUD_SHADE, smoothstep(*CLOUD_COVER, cover)) * overcast)
        return lerp_color(night, day, light)

    def emissive(self, index, seconds, phase, light, color):
        crystal = self.corruption.crystal(index, seconds, light)
        if crystal:
            color = lerp_color(color, COLORS["crystal"], crystal)
        flash = self.corruption.flash(index, seconds)
        if flash:
            color = lerp_color(color, COLORS["essence"], PURIFY_LIGHT * flash)
        glint = max((pulse(((seconds - begin) % DURATION_SECONDS) / GLINT_SECONDS)
                     for begin in self.glints.get(index, ())), default=0.0)
        if glint:
            color = lerp_color(color, COLORS["snow"], GLINT_LIGHT * glint * lerp(GLINT_NIGHT, 1.0, light))
        flicker = self.windows.get(index)
        if flicker and light < 1:
            lamp = (1 - light) * lerp(*WINDOW_FLICKER, flicker.sample(phase * WINDOW_CELLS))
            color = lerp_color(color, COLORS["lamp glow"], lamp)
        return color

    def splat(self, colors, sparks):
        for turn, height, color, core, reach, light in sparks:
            if light <= 0:
                continue
            center = on_cone(turn, height, self.radius_at)
            for index, position in enumerate(self.positions):
                if abs(position[1] - height) < reach:
                    weight = light * glow(math.dist(center, position), core, reach)
                    if weight > 0:
                        colors[index] = lerp_color(colors[index], color, min(1.0, weight))
        return colors

    def frame(self, frame):
        seconds, phase = frame / FPS, frame / FRAMES
        light = daylight(seconds)
        overcast = lerp(1.0, RAIN_OVERCAST, window(seconds, *RAIN, RAIN_RAMP))
        colors = [self.emissive(index, seconds, phase, light, self.lit(index, seconds, phase, light, overcast))
                  for index in range(len(self.positions))]
        sparks = [*self.winter.sparks(seconds, light), *self.spring.sparks(seconds)]
        for monster in self.monsters:
            sparks.extend(monster.sparks(seconds))
        return b"".join(to_bytes(color) for color in self.splat(colors, sparks))


if __name__ == "__main__":
    world = RiseToRuins(load_layout(sys.argv[1]))
    frames = [world.frame(frame) for frame in range(FRAMES)]
    write_movie(sys.argv[2], frames)
    print(f"frames={len(frames)} bytes={sum(map(len, frames))} fps={FPS} seconds={DURATION_SECONDS}")
