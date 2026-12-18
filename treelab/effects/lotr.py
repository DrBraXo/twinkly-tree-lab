"""The Lord of the Rings on the tree: a 180 s loop following the Ring from the Shire to the Grey Havens.

Shire: green hills under a golden afternoon, fireflies, then Gandalf's fireworks.
Ring: the One Ring circles the tree in the dark, gold with a running glint; the fiery letters wake on the band.
Lorien: a silver-blue night, mallorn leaves drifting down, then the light of the Phial grows from the top.
Moria: fire climbs from the abyss, Gandalf's staff flares white, and the flame falls back down.
Eye: Mordor ash over a lava glow, the lidless Eye burns at the top and slowly searches around the tree.
Helm's Deep: rain and lightning at night, then dawn floods down from the top and the riders charge around.
Mount Doom: lava rising, a gold point falls into it, a flash, the eruption, then ash and dying embers.
Grey Havens: a dusk sea, stars over it, a white ship sailing off along the horizon; the loop returns to the Shire.
Scenes hand over with a wipe rising from the bottom through a dark seam, as in hunt.py.
Every LED goes through one brightness lift at the end: the peak channel follows 255 * (peak / 255) ** BRIGHTNESS_LIFT
and the other channels keep their ratio to it, so dark scenes get brighter while hue and saturation stay put.
"""
import math
import random
import sys

from treelab.tree_kit import (Noise1D, Noise3D, angle_turns, circular_turns, cone_radius_by_height, dimmed, fade_through_dark,
                      glow, gradient, lerp, lerp_color, led_value, load_layout, normalized_heights, on_cone, smoothstep,
                      to_bytes, write_movie)

FPS = 15
SEED = 1954
SEQUENCE = (("shire", 26), ("ring", 20), ("lorien", 22), ("moria", 22),
            ("eye", 24), ("helms deep", 20), ("doom", 22), ("havens", 24))
DURATION_SECONDS = sum(seconds for _, seconds in SEQUENCE)
FRAMES = FPS * DURATION_SECONDS
STARTS = tuple(sum(seconds for _, seconds in SEQUENCE[:index]) for index in range(len(SEQUENCE)))
TRANSITION_SECONDS = 3.0
SEAM = 0.2
NOISE_CELL_SECONDS = 4
TIME_CELLS = round(DURATION_SECONDS / NOISE_CELL_SECONDS)
TEXTURE_CELLS = (5, 4, TIME_CELLS)
FLAME_RISES = DURATION_SECONDS // 4
BRIGHTNESS_LIFT = 0.78

# (name, sRGB, peak LED value, share of the white part kept)
SOURCES = (
    ("deep grass", (24, 70, 20), 45, 0.2), ("grass", (86, 160, 40), 120, 0.2), ("sun gold", (255, 196, 90), 170, 0.3),
    ("peach", (240, 170, 130), 70, 0.5), ("afternoon blue", (120, 170, 230), 50, 0.4),
    ("firefly", (255, 220, 90), 230, 0.0), ("firework green", (60, 255, 90), 255, 0.0),
    ("firework gold", (255, 200, 60), 255, 0.1), ("firework red", (255, 60, 40), 255, 0.0),
    ("dark ember", (60, 20, 8), 14, 0.0), ("ring gold", (255, 190, 60), 230, 0.15), ("glint", (255, 240, 200), 255, 0.6),
    ("letter fire", (255, 80, 20), 255, 0.0), ("ring heat", (200, 40, 10), 70, 0.0),
    ("elf night", (20, 40, 80), 30, 0.3), ("elf mist", (150, 190, 230), 70, 0.6), ("mallorn", (230, 210, 140), 170, 0.4),
    ("phial", (210, 235, 255), 255, 0.7),
    ("stone", (60, 55, 60), 14, 1.0), ("flame red", (180, 30, 10), 150, 0.0), ("flame", (255, 100, 20), 230, 0.0),
    ("flame core", (255, 200, 80), 255, 0.1), ("staff", (200, 220, 255), 255, 0.8),
    ("ash", (40, 20, 18), 10, 0.6), ("smoke", (90, 30, 20), 28, 0.3), ("lava", (255, 70, 10), 200, 0.0),
    ("iris edge", (200, 20, 5), 200, 0.0), ("iris", (255, 110, 10), 240, 0.0), ("iris core", (255, 220, 120), 255, 0.2),
    ("slit", (20, 0, 0), 6, 0.0),
    ("storm", (30, 40, 60), 22, 0.6), ("rain", (150, 180, 230), 110, 0.6), ("lightning", (220, 230, 255), 255, 0.8),
    ("dawn", (255, 245, 220), 230, 0.7), ("rohan green", (40, 140, 40), 130, 0.1), ("rohan gold", (255, 190, 50), 230, 0.1),
    ("sea", (30, 50, 80), 40, 0.4), ("sea crest", (110, 140, 170), 70, 0.6), ("sunset", (255, 150, 90), 150, 0.3),
    ("rose", (200, 120, 150), 60, 0.5), ("dusk", (60, 60, 120), 35, 0.4), ("night top", (15, 20, 50), 18, 0.4),
    ("star", (220, 230, 255), 200, 0.8), ("ship", (255, 250, 235), 255, 0.8),
)
COLORS = {name: led_value(srgb, peak, keep_white) for name, srgb, peak, keep_white in SOURCES}

SHIRE_HILL = (0.26, 0.12)
SHIRE_HILL_TURN_CELLS = 4
SHIRE_SKY = ((0.0, COLORS["sun gold"]), (0.25, COLORS["peach"]), (1.0, COLORS["afternoon blue"]))
FIREFLIES = 26
FIREFLY_SECONDS = 1.6
FIREFLY_TOP = 0.45
FIREWORKS = ((15.5, "firework green"), (18.0, "firework gold"), (20.0, "firework red"), (21.6, "firework green"))
ROCKET_SECONDS = 1.3
BURST_SECONDS = 2.2
BURST_RADIUS = 0.55
BURST_HEIGHTS = (0.62, 0.82)

RING_HEIGHT, RING_TILT, RING_WOBBLE = 0.52, 0.12, 0.04
RING_SPIN_TURNS_PER_SECOND = 0.06
RING_CORE, RING_REACH = 0.025, 0.075
GLINT_TURNS_PER_SECOND = 0.35
LETTERS = (0.35, 0.85)
LETTER_CELLS = 28

LEAVES = 22
LEAF_FALL_SECONDS = (7.0, 11.0)
LEAF_CORE, LEAF_REACH = 0.04, 0.11
PHIAL_FROM = 0.5
PHIAL_REACH = (0.08, 0.9)
PHIAL_PULSE_SECONDS = 2.5

MORIA_RISE = (0.0, 0.5)
MORIA_STAFF = 0.55
MORIA_FLARE = 0.62
MORIA_FALL = (0.66, 0.92)
FIRE_TOP = 0.68
FLAME_DEPTH = 0.22

EYE_HEIGHT = 0.8
EYE_HALF_ARC, EYE_HALF_HEIGHT = 0.45, 0.17
EYE_SEARCH_TURNS = 1.0
SLIT_HALF_ARC = 0.06
LAVA_TOP = 0.2

STORM_UNTIL = 0.4
DAWN_FLOOD = (0.4, 0.62)
RAIN_COLUMNS = 40
RAIN_FALL_SECONDS = 1.1
LIGHTNING_AT = (0.12, 0.27, 0.34)
LIGHTNING_SECONDS = 0.35
RIDERS = 14
RIDER_TURNS_PER_SECOND = (0.12, 0.2)
RIDER_HEIGHTS = (0.08, 0.35)

DOOM_LAVA = (0.15, 0.3)
RING_FALL = (0.28, 0.48)
ERUPTION = (0.5, 0.66)
COLLAPSE = (0.7, 0.95)
EMBERS = 40

HORIZON = 0.33
HAVENS_SKY = ((HORIZON, COLORS["sunset"]), (0.5, COLORS["rose"]), (0.72, COLORS["dusk"]), (1.0, COLORS["night top"]))
STARS = 24
STAR_FROM = 0.62
SHIP_TURNS = 0.5
SHIP_CORE, SHIP_REACH = 0.04, (0.16, 0.05)


def timeline(seconds):
    """(scene, next scene, wipe progress 0..1) during a handover, else (scene, None, None)."""
    for index, start in enumerate(STARTS):
        delta = (seconds - start + DURATION_SECONDS / 2) % DURATION_SECONDS - DURATION_SECONDS / 2
        if abs(delta) < TRANSITION_SECONDS / 2:
            return (index - 1) % len(SEQUENCE), index, delta / TRANSITION_SECONDS + 0.5
    return sum(1 for start in STARTS[1:] if seconds >= start), None, None


def blip(age, seconds):
    """0 -> 1 -> 0 over a short event."""
    share = age / seconds
    return math.sin(math.pi * share) ** 2 if 0 <= share <= 1 else 0.0


def lifted(color):
    """Brighter, same hue: the peak channel lifted on a curve, the other channels scaled with it."""
    peak = max(color)
    if peak <= 0:
        return color
    scale = 255 * (min(peak, 255) / 255) ** BRIGHTNESS_LIFT / peak
    return tuple(channel * scale for channel in color)


def fire_color(heat):
    return gradient(((0.0, (0, 0, 0)), (0.3, COLORS["flame red"]), (0.7, COLORS["flame"]), (1.0, COLORS["flame core"])),
                    heat)


class MiddleEarth:
    def __init__(self, points):
        rng = random.Random(SEED)
        self.heights = normalized_heights(points)
        self.turns = angle_turns(points)
        self.radius_at = cone_radius_by_height(points, self.heights)
        self.positions = [(x, height, z) for (x, _, z), height in zip(points, self.heights)]
        self.texture = Noise3D(*TEXTURE_CELLS, rng)
        self.flames = Noise3D(*TEXTURE_CELLS, rng)
        self.hills = Noise1D(SHIRE_HILL_TURN_CELLS, rng)
        self.letters = Noise1D(LETTER_CELLS, rng)
        self.leds = len(points)
        self.renderers = {"shire": self.shire, "ring": self.ring, "lorien": self.lorien, "moria": self.moria,
                          "eye": self.eye, "helms deep": self.helms_deep, "doom": self.doom, "havens": self.havens}
        self.events = {kind: self.plan(rng, kind, seconds) for kind, seconds in SEQUENCE}

    def plan(self, rng, kind, seconds):
        low_leds = [index for index, height in enumerate(self.heights) if height < FIREFLY_TOP]
        top_leds = [index for index, height in enumerate(self.heights) if height > STAR_FROM]
        if kind == "shire":
            return {"fireflies": [(rng.uniform(0, seconds - FIREFLY_SECONDS), rng.choice(low_leds)) for _ in range(FIREFLIES)],
                    "fireworks": [(at, color, rng.random(), rng.uniform(*BURST_HEIGHTS)) for at, color in FIREWORKS]}
        if kind == "lorien":
            return [(rng.random(), rng.uniform(*LEAF_FALL_SECONDS), rng.random()) for _ in range(LEAVES)]
        if kind == "helms deep":
            return {"rain": [(rng.random(), rng.random()) for _ in range(RAIN_COLUMNS)],
                    "riders": [(rng.random(), rng.uniform(*RIDER_TURNS_PER_SECOND), rng.uniform(*RIDER_HEIGHTS))
                               for _ in range(RIDERS)]}
        if kind == "doom":
            return [(rng.randrange(self.leds), rng.random()) for _ in range(EMBERS)]
        if kind == "havens":
            return [(rng.choice(top_leds), rng.uniform(2.0, 4.0), rng.random()) for _ in range(STARS)]
        return None

    def light(self, turn, height, phase, low, high):
        cells_u, cells_v, cells_w = TEXTURE_CELLS
        return lerp(low, high, self.texture.sample(turn * cells_u, height * cells_v, phase * cells_w))

    def flame(self, turn, height, phase):
        """Flame texture scrolling up a whole number of cells per loop."""
        cells_u, cells_v, cells_w = TEXTURE_CELLS
        return self.flames.sample(turn * cells_u, (height - phase * FLAME_RISES) * cells_v, phase * cells_w)

    def arc(self, turn, other, height):
        return circular_turns(turn, other) * 2 * math.pi * self.radius_at(height)

    def shire(self, events, local, phase):
        colors = []
        for turn, height in zip(self.turns, self.heights):
            hill = SHIRE_HILL[0] + SHIRE_HILL[1] * self.hills.sample(turn * SHIRE_HILL_TURN_CELLS)
            if height < hill:
                sunlit = self.light(turn, height, phase, 0.6, 1.0)
                colors.append(dimmed(lerp_color(COLORS["deep grass"], COLORS["grass"], height / hill), sunlit))
            else:
                colors.append(gradient(SHIRE_SKY, (height - hill) / (1 - hill)))
        for start, index in events["fireflies"]:
            colors[index] = lerp_color(colors[index], COLORS["firefly"], blip(local - start, FIREFLY_SECONDS))
        for launch, color, turn, burst_height in events["fireworks"]:
            self.firework(colors, local - launch, COLORS[color], turn, burst_height)
        return colors

    def firework(self, colors, age, color, turn, burst_height):
        if age < 0 or age > ROCKET_SECONDS + BURST_SECONDS:
            return
        if age < ROCKET_SECONDS:
            rocket = on_cone(turn, lerp(0.05, burst_height, smoothstep(0, 1, age / ROCKET_SECONDS)), self.radius_at)
            for index, position in enumerate(self.positions):
                spark = glow(math.dist(rocket, position), 0.04, 0.1)
                colors[index] = lerp_color(colors[index], COLORS["firework gold"], spark)
            return
        share = (age - ROCKET_SECONDS) / BURST_SECONDS
        center = on_cone(turn, burst_height, self.radius_at)
        shell = BURST_RADIUS * smoothstep(0, 0.6, share)
        for index, position in enumerate(self.positions):
            twinkle = 0.6 + 0.4 * math.sin(index * 12.9898 + age * 23.0)
            spark = glow(abs(math.dist(center, position) - shell), 0.03, 0.1) * (1 - share) * twinkle
            colors[index] = lerp_color(colors[index], color, spark)

    def ring(self, _, local, phase):
        seconds = SEQUENCE[1][1]
        presence = smoothstep(0, 2.5, local) * (1 - smoothstep(seconds - 2, seconds, local))
        spin = local * RING_SPIN_TURNS_PER_SECOND
        center = RING_HEIGHT + RING_WOBBLE * math.sin(2 * math.pi * local / seconds)
        glint_turn = local * GLINT_TURNS_PER_SECOND
        letters = blip(local / seconds - LETTERS[0], LETTERS[1] - LETTERS[0])
        colors = []
        for turn, height in zip(self.turns, self.heights):
            base = dimmed(COLORS["dark ember"], self.light(turn, height, phase, 0.4, 1.0))
            band_height = center + RING_TILT * math.cos(2 * math.pi * (turn - spin))
            band = presence * glow(abs(height - band_height), RING_CORE, RING_REACH)
            heat = presence * letters * glow(abs(height - band_height), RING_REACH, 3 * RING_REACH)
            color = lerp_color(base, COLORS["ring heat"], 0.8 * heat)
            gold = lerp_color(COLORS["ring gold"], COLORS["glint"], glow(circular_turns(turn, glint_turn), 0.02, 0.12))
            letter = letters * smoothstep(0.5, 0.7, self.letters.sample((turn - spin) * LETTER_CELLS + local * 0.4))
            colors.append(lerp_color(color, lerp_color(gold, COLORS["letter fire"], letter), band))
        return colors

    def lorien(self, leaves, local, phase):
        seconds = SEQUENCE[2][1]
        phial = smoothstep(PHIAL_FROM, 1.0, local / seconds)
        reach = lerp(*PHIAL_REACH, phial) * (1 + 0.08 * math.sin(2 * math.pi * local / PHIAL_PULSE_SECONDS))
        top = (0.0, 1.02, 0.0)
        centers = []
        for turn, fall_seconds, offset in leaves:
            fall = (local / fall_seconds + offset) % 1.0
            sway = 0.04 * math.sin(2 * math.pi * (local / 3 + offset))
            centers.append((on_cone(turn + sway, 1.05 - 1.15 * fall, self.radius_at), math.sin(math.pi * fall)))
        colors = []
        for turn, height, position in zip(self.turns, self.heights, self.positions):
            mist = smoothstep(0.45, 0.9, self.light(turn, height, phase, 0, 1))
            color = lerp_color(COLORS["elf night"], COLORS["elf mist"], 0.6 * mist)
            leaf = max(fade * glow(math.dist(center, position), LEAF_CORE, LEAF_REACH) for center, fade in centers)
            color = lerp_color(color, COLORS["mallorn"], leaf * (1 - 0.6 * phial))
            light = phial * glow(math.dist(top, position), 0.05, reach)
            colors.append(lerp_color(color, COLORS["phial"], light))
        return colors

    def moria(self, _, local, phase):
        share = local / SEQUENCE[3][1]
        front = FIRE_TOP * (smoothstep(*MORIA_RISE, share) - smoothstep(*MORIA_FALL, share))
        staff = smoothstep(MORIA_STAFF - 0.05, MORIA_STAFF, share) * (1 - smoothstep(0.9, 1.0, share))
        flare = blip(share - MORIA_FLARE + 0.04, 0.12)
        colors = []
        for turn, height in zip(self.turns, self.heights):
            color = dimmed(COLORS["stone"], self.light(turn, height, phase, 0.5, 1.0))
            depth = (front - height) / FLAME_DEPTH
            if depth > -1:
                heat = self.flame(turn, height, phase) * smoothstep(-1.0, 0.5, depth) * (0.7 + 0.3 * min(depth, 1))
                color = lerp_color(color, fire_color(heat), smoothstep(0.1, 0.35, heat))
            light = staff * glow(abs(height - 0.86), 0.04, 0.2) + flare * (0.35 + 0.65 * smoothstep(0.3, 0.9, height))
            colors.append(lerp_color(color, COLORS["staff"], min(1.0, light)))
        return colors

    def eye(self, _, local, phase):
        seconds = SEQUENCE[4][1]
        gaze = EYE_SEARCH_TURNS * local / seconds
        open_share = smoothstep(0.5, 3.0, local) * (1 - smoothstep(seconds - 1.5, seconds, local))
        colors = []
        for turn, height in zip(self.turns, self.heights):
            smoke = self.light(turn, height, phase, 0, 1)
            color = lerp_color(COLORS["ash"], COLORS["smoke"], smoothstep(0.5, 0.9, smoke))
            if height < LAVA_TOP:
                lava = self.flame(turn, height, phase)
                color = lerp_color(color, COLORS["lava"], smoothstep(LAVA_TOP, 0.0, height) * (0.5 + 0.5 * lava))
            arc = self.arc(turn, gaze, height)
            lift = 0.03 * (self.flame(turn, height, phase) - 0.5)
            reach = math.hypot(arc / EYE_HALF_ARC, (height - EYE_HEIGHT - lift) / EYE_HALF_HEIGHT)
            if reach < 1.6:
                iris = gradient(((0.0, COLORS["iris core"]), (0.45, COLORS["iris"]), (0.85, COLORS["iris edge"]),
                                 (1.6, color)), reach)
                slit = glow(arc, SLIT_HALF_ARC * 0.4, SLIT_HALF_ARC) * glow(abs(height - EYE_HEIGHT), 0.07, 0.16)
                color = lerp_color(color, lerp_color(iris, COLORS["slit"], slit), open_share)
            colors.append(color)
        return colors

    def helms_deep(self, events, local, phase):
        share = local / SEQUENCE[5][1]
        storm = 1 - smoothstep(STORM_UNTIL - 0.05, STORM_UNTIL + 0.1, share)
        dawn_front = 1.1 - 1.3 * smoothstep(*DAWN_FLOOD, share)
        flash = max(blip(share - at, LIGHTNING_SECONDS / SEQUENCE[5][1]) for at in LIGHTNING_AT)
        riders = 1 - storm
        rider_centers = [on_cone(start + speed * local, height + 0.03 * math.sin(local * 6 + start * 9), self.radius_at)
                         for start, speed, height in events["riders"]]
        colors = []
        for turn, height, position in zip(self.turns, self.heights, self.positions):
            night = dimmed(COLORS["storm"], self.light(turn, height, phase, 0.5, 1.0))
            rain = max(glow(circular_turns(turn, column), 0.008, 0.03)
                       * blip((height - (1.1 - 1.3 * ((local / RAIN_FALL_SECONDS + offset) % 1.0))), 0.12)
                       for column, offset in events["rain"])
            night = lerp_color(night, COLORS["rain"], 0.7 * rain)
            night = lerp_color(night, COLORS["lightning"], 0.45 * flash)
            day = gradient(((0.0, COLORS["rohan green"]), (0.45, COLORS["rohan gold"]), (1.0, COLORS["dawn"])), height)
            day = dimmed(day, self.light(turn, height, phase, 0.55, 1.0))
            dawn = smoothstep(dawn_front - 0.1, dawn_front + 0.1, height) * (1 - storm * 0.5)
            color = lerp_color(night, day, dawn)
            charge = riders * max(glow(math.dist(center, position), 0.04, 0.1) for center in rider_centers)
            colors.append(lerp_color(color, COLORS["dawn"], charge))
        return colors

    def doom(self, embers, local, phase):
        seconds = SEQUENCE[6][1]
        share = local / seconds
        collapse = smoothstep(*COLLAPSE, share)
        lava_top = lerp(*DOOM_LAVA, smoothstep(0, ERUPTION[0], share))
        lava_top = lerp(lava_top, 1.05, smoothstep(*ERUPTION, share) * (1 - collapse))
        lava_top = lerp(lava_top, DOOM_LAVA[0], collapse)
        falling = smoothstep(*RING_FALL, share)
        ring_point = on_cone(0.75, lerp(0.95, DOOM_LAVA[1], falling), self.radius_at)
        ring_shown = smoothstep(RING_FALL[0] - 0.04, RING_FALL[0], share) * (1 - smoothstep(RING_FALL[1], RING_FALL[1] + 0.02, share))
        impact = blip(share - RING_FALL[1], 0.1)
        colors = []
        for turn, height, position in zip(self.turns, self.heights, self.positions):
            color = lerp_color(COLORS["ash"], COLORS["smoke"], smoothstep(0.55, 0.9, self.light(turn, height, phase, 0, 1)))
            depth = (lava_top - height) / FLAME_DEPTH
            if depth > -1:
                heat = (0.6 + 0.4 * self.flame(turn, height, phase)) * smoothstep(-1.0, 0.3, depth)
                color = lerp_color(color, fire_color(heat), smoothstep(0.15, 0.5, heat))
            color = lerp_color(color, COLORS["ring gold"], ring_shown * glow(math.dist(ring_point, position), 0.04, 0.1))
            colors.append(lerp_color(color, COLORS["flame core"], impact * (1 - 0.5 * height)))
        for index, offset in embers:
            glowing = collapse * (1 - smoothstep(0.85, 1.0, share)) * math.sin(math.pi * ((local * 0.7 + offset) % 1.0)) ** 2
            colors[index] = lerp_color(colors[index], COLORS["flame"], glowing)
        return colors

    def havens(self, stars, local, phase):
        seconds = SEQUENCE[7][1]
        sail = local / seconds
        ship = on_cone(0.75 - SHIP_TURNS * sail, HORIZON + 0.02, self.radius_at)
        ship_reach = lerp(*SHIP_REACH, sail)
        ship_light = smoothstep(0, 0.1, sail) * (1 - smoothstep(0.75, 1.0, sail))
        colors = []
        for turn, height, position in zip(self.turns, self.heights, self.positions):
            if height < HORIZON:
                cells_u, cells_v, cells_w = TEXTURE_CELLS
                wave = self.texture.sample(turn * cells_u * 2 + local * 0.2, height * cells_v * 2, phase * cells_w)
                color = lerp_color(COLORS["sea"], COLORS["sea crest"], smoothstep(0.55, 0.9, wave))
                color = lerp_color(color, COLORS["sunset"], 0.5 * smoothstep(HORIZON - 0.1, HORIZON, height))
            else:
                color = gradient(HAVENS_SKY, height)
            spark = ship_light * glow(math.dist(ship, position), SHIP_CORE, max(ship_reach, SHIP_CORE * 1.5))
            colors.append(lerp_color(color, COLORS["ship"], spark))
        for index, period, offset in stars:
            twinkle = 0.5 + 0.5 * math.sin(2 * math.pi * (local / period + offset))
            colors[index] = lerp_color(colors[index], COLORS["star"], smoothstep(0.1, 0.4, sail) * twinkle)
        return colors

    def render(self, index, seconds, phase):
        kind = SEQUENCE[index][0]
        local = (seconds - STARTS[index] + DURATION_SECONDS / 2) % DURATION_SECONDS - DURATION_SECONDS / 2
        return self.renderers[kind](self.events[kind], local, phase)

    def frame(self, frame):
        seconds, phase = frame / FPS, frame / FRAMES
        scene, next_scene, progress = timeline(seconds)
        colors = self.render(scene, seconds, phase)
        if next_scene is not None:
            arriving = self.render(next_scene, seconds, phase)
            front = lerp(-SEAM, 1 + SEAM, progress)
            colors = [fade_through_dark(leaving, entering, smoothstep(height - SEAM, height + SEAM, front))
                      for leaving, entering, height in zip(colors, arriving, self.heights)]
        return b"".join(to_bytes(lifted(color)) for color in colors)


if __name__ == "__main__":
    world = MiddleEarth(load_layout(sys.argv[1]))
    frames = [world.frame(frame) for frame in range(FRAMES)]
    write_movie(sys.argv[2], frames)
    print(f"frames={len(frames)} bytes={sum(map(len, frames))} fps={FPS} seconds={DURATION_SECONDS}")
