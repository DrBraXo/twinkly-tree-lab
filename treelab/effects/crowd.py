"""Yandex Crowd colors on the tree: a pink-to-yellow wave rising through a violet base.

Palette from the Yandex Crowd logo (three people: orange, amber, yellow on a blue-violet circle) and
crowd.yandex.ru (pink buttons). Brand colors are pastel; on LEDs the pastel part is white, so every
color is saturated (third channel 0). Everything is periodic over the loop: whole waves, whole tilt
turns, noise sampled in whole periods.
"""
import math
import random
import sys

from treelab.tree_kit import (Noise3D, angle_turns, fade_through_dark, gradient, lerp_color, load_layout, normalized_heights,
                      saturate_led, smoothstep, srgb_to_led, to_bytes, write_movie)

FPS = 15
DURATION_SECONDS = 64
FRAMES = FPS * DURATION_SECONDS
SEED = 2041

PERSON_COLORS = [(255, 134, 46), (255, 187, 56), (255, 229, 93)]
# Fire v1 showed (255,190,30) as white on the tree, so the pale logo yellow is capped below it.
YELLOW_LED_GREEN_CAP = 175
# Logo circle with its white part removed; a little red keeps it blue-violet instead of pure blue.
BLUE_VIOLET = (40, 0, 255)
# The violet that read right on the tree in Fire Violet.
VIOLET = (115, 0, 255)
# Brand pink is pastel; on LEDs pink needs red well above blue or it merges into the violet base.
PINK = (255, 0, 140)

VIOLET_BY_HEIGHT = 0.6
VIOLET_CLOUD_RANGE = 1.2
VIOLET_CLOUD_CELLS = (5, 3, 12)
SHIMMER_BASE, SHIMMER_RANGE = 0.7, 0.3
SHIMMER_CELLS = (5, 3, 16)

WAVES_PER_LOOP = 4
WAVE_PERIOD_HEIGHTS = 0.8
WAVE_TILT = 0.3
TILT_TURNS_PER_LOOP = 1
PINK_RISE = (0.40, 0.48)
YELLOW_FALL = (0.80, 0.92)
VIOLET_FADE_IN_START = 0.4

GLINTS_PER_SECOND = 4.0
GLINT_LIFE_SECONDS = (3.0, 5.0)
GLINT_RADIUS = 0.2
GLINT_MAX = 0.95


def person_led_colors():
    orange, amber, yellow = [saturate_led(srgb_to_led(color)) for color in PERSON_COLORS]
    return orange, amber, (yellow[0], min(yellow[1], YELLOW_LED_GREEN_CAP), yellow[2])


class CrowdWave:
    """Violet base, then pink, orange, amber, pale yellow leading, then a dark dip back to violet.

    A tilted plane, not a helix: the back of the tree shows through the branches and a helix there
    slopes the other way, which turns stripes into confetti.
    """

    def __init__(self):
        orange, amber, yellow = person_led_colors()
        self.yellow = yellow
        self.warm_stops = [(0.48, PINK), (0.52, PINK), (0.60, orange), (0.68, amber), (0.76, yellow), (YELLOW_FALL[0], yellow)]

    def cycle(self, position, phase):
        x, height, z = position
        tilt_angle = 2 * math.pi * phase * TILT_TURNS_PER_LOOP
        level = height + WAVE_TILT * (x * math.cos(tilt_angle) + z * math.sin(tilt_angle))
        return (level / WAVE_PERIOD_HEIGHTS - phase * WAVES_PER_LOOP) % 1.0

    def color(self, cycle, base):
        """Returns the color and how much of the wave (not base) it is."""
        if cycle < PINK_RISE[0] or cycle >= YELLOW_FALL[1]:
            return base, 0.0
        if cycle < PINK_RISE[1]:
            share = smoothstep(*PINK_RISE, cycle)
            return lerp_color(base, PINK, share), share
        if cycle >= YELLOW_FALL[0]:
            share = (cycle - YELLOW_FALL[0]) / (YELLOW_FALL[1] - YELLOW_FALL[0])
            return fade_through_dark(self.yellow, base, share), 1 - smoothstep(VIOLET_FADE_IN_START, 1.0, share)
        return gradient(self.warm_stops, cycle), 1.0


class VioletBase:
    """Blue-violet low, violet high, with slow violet clouds drifting through and a brightness shimmer."""

    def __init__(self, rng):
        self.clouds = Noise3D(*VIOLET_CLOUD_CELLS, rng)
        self.shimmer = Noise3D(*SHIMMER_CELLS, rng)

    def color(self, turn, height, phase):
        cloud_u, cloud_v, cloud_w = VIOLET_CLOUD_CELLS
        cloud = self.clouds.sample(turn * cloud_u, height * cloud_v, phase * cloud_w)
        violet_share = min(1.0, max(0.0, height * VIOLET_BY_HEIGHT + (cloud - 0.5) * VIOLET_CLOUD_RANGE + 0.2))
        shimmer_u, shimmer_v, shimmer_w = SHIMMER_CELLS
        light = SHIMMER_BASE + SHIMMER_RANGE * self.shimmer.sample(turn * shimmer_u, height * shimmer_v, phase * shimmer_w)
        return tuple(channel * light for channel in lerp_color(BLUE_VIOLET, VIOLET, violet_share))


def make_glints(rng, positions):
    glints = []
    for _ in range(round(GLINTS_PER_SECOND * DURATION_SECONDS)):
        center = positions[rng.randrange(len(positions))]
        reach = [(index, 1 - math.dist(center, position) / GLINT_RADIUS)
                 for index, position in enumerate(positions) if math.dist(center, position) < GLINT_RADIUS]
        glints.append({"birth": rng.randrange(FRAMES), "life": round(rng.uniform(*GLINT_LIFE_SECONDS) * FPS), "reach": reach})
    return glints


def glint_weights(frame, glints, count):
    weights = [0.0] * count
    for glint in glints:
        age = (frame - glint["birth"]) % FRAMES
        if age >= glint["life"]:
            continue
        envelope = math.sin(math.pi * age / glint["life"]) ** 2
        for index, falloff in glint["reach"]:
            weights[index] = max(weights[index], GLINT_MAX * envelope * falloff)
    return weights


def render_frames(points):
    heights = normalized_heights(points)
    turns = angle_turns(points)
    positions = [(x, height, z) for (x, _, z), height in zip(points, heights)]
    rng = random.Random(SEED)
    base_field = VioletBase(rng)
    glints = make_glints(rng, positions)
    wave = CrowdWave()
    frames = []
    for frame in range(FRAMES):
        phase = frame / FRAMES
        glows = glint_weights(frame, glints, len(points))
        data = bytearray()
        for turn, height, position, glow in zip(turns, heights, positions, glows):
            base = base_field.color(turn, height, phase)
            color, wave_share = wave.color(wave.cycle(position, phase), base)
            data.extend(to_bytes(lerp_color(color, PINK, glow * (1 - wave_share))))
        frames.append(bytes(data))
    return frames


if __name__ == "__main__":
    frames = render_frames(load_layout(sys.argv[1]))
    write_movie(sys.argv[2], frames)
    print(f"frames={len(frames)} bytes={sum(map(len, frames))} fps={FPS} seconds={DURATION_SECONDS}")
