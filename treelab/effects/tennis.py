"""Tennis on the tree: an optic-yellow ball rallying over a blue hard court with white lines.

Court lines are rings at real proportions (baseline to service line 18 ft, service line to net 21 ft),
centre service lines repeat around the trunk so the court reads from any side. The ball plays a looping
rally baseline to baseline, a second ball rallies on the far side of the tree. Deliberately not the
Ukrainian flag: yellow is only the two balls (a few LEDs each), the balls are green-leaning optic
yellow rather than golden, and blue fills the whole tree with no blue/yellow split.
"""
import math
import random
import sys

from treelab.tree_kit import (Noise1D, Noise3D, angle_turns, circular_turns, cone_radius_by_height, fade_through_dark,
                      led_color, lerp, lerp_color, load_layout, normalized_heights, smoothstep, to_bytes, write_movie)

FPS = 15
DURATION_SECONDS = 64
FRAMES = FPS * DURATION_SECONDS
SEED = 2077

COURT_BLUE = led_color((54, 104, 168))
RUNOFF_BLUE = led_color((38, 66, 120), peak=150)
LINE_WHITE = (220, 220, 220)
OPTIC_YELLOW = (223, 255, 79)
LEMON = (255, 255, 0)
# Optic yellow saturates to a lime on LEDs; halfway to lemon it still reads as a yellow ball.
BALL = lerp_color(led_color(OPTIC_YELLOW), LEMON, 0.5)

BASELINE_MARGIN = 0.06
HALF_COURT = 0.5 - BASELINE_MARGIN
SERVICE_FROM_BASELINE = HALF_COURT * 18 / 39
LINE_RINGS = (BASELINE_MARGIN, BASELINE_MARGIN + SERVICE_FROM_BASELINE,
              1 - BASELINE_MARGIN - SERVICE_FROM_BASELINE, 1 - BASELINE_MARGIN)
NET_HEIGHT = 0.5
CENTER_LINE_TURNS = (0.0, 1 / 3, 2 / 3)
LINE_HALF_WIDTH = 0.012
LINE_SOFT = 0.022
NET_MESH_DEPTH = 0.06
NET_MESH_DIM = 0.35

SHIMMER_CELLS = (5, 3, 12)
SHIMMER_BASE, SHIMMER_RANGE = 0.8, 0.2

SHOT_SECONDS = (1.2, 1.7)
END_HEIGHTS = ((0.03, 0.15), (0.85, 0.97))
CROSS_COURT_TURNS = 0.22
BOUNCE_AT = 0.7
BOUNCE_WIDTH = 0.06
BOUNCE_SWELL = 0.4
BALL_CORE = 0.1
BALL_RADIUS = 0.18
BALL_FADE_IN_START = 0.25
TRAIL_SAMPLES = 4
TRAIL_STEP_SECONDS = 0.07
OPPOSITE_WOBBLE_TURNS = 0.12
OPPOSITE_WOBBLE_CELLS = 8


def line_weight(distance):
    return 1.0 - smoothstep(LINE_HALF_WIDTH, LINE_HALF_WIDTH + LINE_SOFT, distance)


class Court:
    """Static court layout per LED (blue, run-off, lines, net) with a slow light shimmer on top."""

    def __init__(self, rng, turns, heights, radius_at):
        self.shimmer = Noise3D(*SHIMMER_CELLS, rng)
        self.bases = [self.layout(turn, height, radius_at) for turn, height in zip(turns, heights)]

    @staticmethod
    def layout(turn, height, radius_at):
        inside = BASELINE_MARGIN <= height <= 1 - BASELINE_MARGIN
        color = COURT_BLUE if inside else RUNOFF_BLUE
        if NET_HEIGHT - NET_MESH_DEPTH <= height < NET_HEIGHT:
            color = tuple(channel * NET_MESH_DIM for channel in color)
        lines = max(line_weight(abs(height - ring)) for ring in LINE_RINGS + (NET_HEIGHT,))
        if LINE_RINGS[1] <= height <= LINE_RINGS[2]:
            arc = 2 * math.pi * radius_at(height)
            lines = max(lines, max(line_weight(circular_turns(turn, line) * arc) for line in CENTER_LINE_TURNS))
        return lerp_color(color, LINE_WHITE, lines), lines

    def color(self, index, turn, height, phase):
        base, lines = self.bases[index]
        cells_u, cells_v, cells_w = SHIMMER_CELLS
        light = SHIMMER_BASE + SHIMMER_RANGE * self.shimmer.sample(turn * cells_u, height * cells_v, phase * cells_w)
        return tuple(channel * lerp(light, 1.0, lines) for channel in base)


class Rally:
    """A closed loop of shots: ends alternate, the angle wanders cross-court, the last shot returns to the first spot."""

    def __init__(self, rng, first_end=0):
        count = 2 * round(DURATION_SECONDS / sum(SHOT_SECONDS))
        turn = rng.random()
        self.spots = []
        for index in range(count):
            self.spots.append((turn % 1.0, rng.uniform(*END_HEIGHTS[(index + first_end) % 2])))
            turn += rng.uniform(-CROSS_COURT_TURNS, CROSS_COURT_TURNS)
        durations = [rng.uniform(*SHOT_SECONDS) for _ in range(count)]
        scale = FRAMES / sum(durations)
        self.starts, elapsed = [], 0.0
        for duration in durations:
            self.starts.append(elapsed)
            elapsed += duration * scale
        self.lengths = [duration * scale for duration in durations]

    def position(self, frame):
        """(turn, height, progress) of the ball at a fractional frame, wrapping over the loop."""
        frame %= FRAMES
        index = max(i for i, start in enumerate(self.starts) if start <= frame)
        progress = (frame - self.starts[index]) / self.lengths[index]
        (turn_from, height_from), (turn_to, height_to) = self.spots[index], self.spots[(index + 1) % len(self.spots)]
        delta = (turn_to - turn_from + 0.5) % 1.0 - 0.5
        return (turn_from + delta * progress) % 1.0, lerp(height_from, height_to, progress), progress


class OppositeRally:
    """Second ball: its own shots and timing, starting at the other end, kept on the far side of the first ball."""

    def __init__(self, rng, lead):
        self.lead = lead
        self.own = Rally(rng, first_end=1)
        self.wobble = Noise1D(OPPOSITE_WOBBLE_CELLS, rng)

    def position(self, frame):
        _, height, progress = self.own.position(frame)
        wobble = (self.wobble.sample((frame % FRAMES) / FRAMES * OPPOSITE_WOBBLE_CELLS) - 0.5) * 2 * OPPOSITE_WOBBLE_TURNS
        return (self.lead.position(frame)[0] + 0.5 + wobble) % 1.0, height, progress


def ball_weights(rallies, frame, positions, radius_at):
    weights = [0.0] * len(positions)
    for rally in rallies:
        add_ball(weights, rally, frame, positions, radius_at)
    return weights


def add_ball(weights, rally, frame, positions, radius_at):
    for sample in range(TRAIL_SAMPLES):
        turn, height, progress = rally.position(frame - sample * TRAIL_STEP_SECONDS * FPS)
        angle = (turn - 0.5) * 2 * math.pi
        radius = radius_at(height)
        center = (radius * math.cos(angle), height, radius * math.sin(angle))
        swell = 1 + BOUNCE_SWELL * math.exp(-((progress - BOUNCE_AT) / BOUNCE_WIDTH) ** 2)
        core, reach = BALL_CORE * swell, BALL_RADIUS * swell
        brightness = (1 - sample / TRAIL_SAMPLES) ** 1.5
        for index, position in enumerate(positions):
            distance = math.dist(center, position)
            if distance < reach:
                weights[index] = max(weights[index], brightness * (1 - smoothstep(core, reach, distance)))


def render_frames(points):
    heights = normalized_heights(points)
    turns = angle_turns(points)
    radius_at = cone_radius_by_height(points, heights)
    positions = [(x, height, z) for (x, _, z), height in zip(points, heights)]
    rng = random.Random(SEED)
    court = Court(rng, turns, heights, radius_at)
    lead = Rally(rng)
    rallies = (lead, OppositeRally(rng, lead))
    frames = []
    for frame in range(FRAMES):
        phase = frame / FRAMES
        balls = ball_weights(rallies, frame, positions, radius_at)
        data = bytearray()
        for index, (turn, height, ball) in enumerate(zip(turns, heights, balls)):
            color = court.color(index, turn, height, phase)
            if ball > 0:
                color = fade_through_dark(color, BALL, ball, fade_in_start=BALL_FADE_IN_START)
            data.extend(to_bytes(color))
        frames.append(bytes(data))
    return frames


if __name__ == "__main__":
    frames = render_frames(load_layout(sys.argv[1]))
    write_movie(sys.argv[2], frames)
    print(f"frames={len(frames)} bytes={sum(map(len, frames))} fps={FPS} seconds={DURATION_SECONDS}")
