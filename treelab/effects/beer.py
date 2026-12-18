"""A glass of beer on the tree: poured, foamed, settled, drunk in sips, poured again. The tree is the glass.

Empty glass glows dim white with a faint reflection. A golden stream falls from the top, accelerating; flowing
highlights run down it. The level rises from the bottom (the cone is wide at the bottom, so it rises slowly first);
where the stream hits, the foam churns. The stream cuts off and its tail falls; the head is tall, then settles into a
small snowy cap. Bubbles rise in chains from a few nucleation sites on the sides. Three or four sips with pauses;
each leaves a faint ring of lacing on the glass. Empty again, next glass. Two glasses per loop (3 and 4 sips).
15 fps is the tree's ceiling, so smoothness comes from small steps per frame and soft edges, not from frame rate.
"""
import math
import random
import sys

from treelab.tree_kit import (Noise3D, angle_turns, circular_turns, cone_radius_by_height, glow, lerp, lerp_color, load_layout,
                      normalized_heights, on_cone, smooth, smoothstep, to_bytes, write_movie)

FPS = 15
SEED = 1516
GLASSES = (3, 4)
STREAM_TURN = 0.75

EMPTY_START = 2.0
STREAM_FALL = 1.4
STREAM_FALL_POWER = 1.5
POUR = 8.5
STREAM_TAIL = 0.6
FOAM_HOLD = 5.0
SETTLE = 4.5
HOLD = 3.0
SIP_SECONDS_PER_LEVEL = 6.0
SIP_MIN = 1.2
# The last sip also takes the rest of the head: given more time, the foam slides down instead of vanishing.
LAST_SIP_EXTRA = 0.8
SIP_GAP = 2.5
EMPTY_END = 1.2

FOAM_POUR = 0.24
FOAM_CAP = 0.14
FOAM_AFTER_SIP = 0.8
FOAM_MIN = 0.03
FOAM_EDGE = 0.045
# A full glass is foam up to the very top: its edge sits past the tree's top so the top LEDs are full foam.
FULL_TOP = 1.0 + FOAM_EDGE
FULL_LEVEL = FULL_TOP - FOAM_POUR
SETTLED_LEVEL = FULL_TOP - FOAM_CAP
STREAM_FRONT = 0.22
STREAM_TOP = 0.985

EMPTY_GLASS = (9, 9, 10)
GLASS_GLINT = (22, 22, 25)
GLINT_TURN = STREAM_TURN + 0.12
GLINT_WIDTH = 0.035
BEER_BOTTOM = (255, 92, 0)
BEER_TOP = (255, 142, 0)
BEER_PEAK = 0.82
STREAM_COLOR = (255, 150, 0)
FOAM_COLOR = (205, 190, 165)
FOAM_SHADE = (150, 135, 110)
CREAM_BAND = 0.03
LACING_COLOR = (70, 66, 60)
LACING_HALF_WIDTH = 0.018
BUBBLE_COLOR = (255, 196, 110)

STREAM_WIDTH = 0.075
STREAM_EDGE = 0.05
STREAM_FLOW_CELLS = 7
STREAM_FLOW_SPEED = 2.2
SPLASH_RADIUS = 0.22
SHIMMER_CELLS = (5, 4)
SHIMMER_DEPTH = 0.12
FOAM_CELLS = (9, 6)
FOAM_DEPTH = 0.18

# Around the whole glass (left, right, back), keeping clear of the stream at STREAM_TURN.
BUBBLE_SITES = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.9)
BUBBLE_EVERY = (3.0, 5.0)
BUBBLE_SPEED = 0.13
BUBBLE_CORE, BUBBLE_REACH = 0.045, 0.11
BUBBLE_SIDE_TURNS = 0.06
BUBBLE_COLUMNS = 100
BUBBLE_LIGHT = 0.75
BUBBLE_FADE_DEPTH = 0.16


def ease(share):
    return smooth(min(1.0, max(0.0, share)))


class Glass:
    """One glass from empty to empty: level, foam, stream and lacing as functions of its own time."""

    def __init__(self, sips, rng):
        self.sips = sips
        self.pour_start = EMPTY_START
        self.stream_down = self.pour_start + STREAM_FALL
        self.pour_end = self.stream_down + POUR
        self.settle_start = self.pour_end + FOAM_HOLD
        self.settled = self.settle_start + SETTLE
        self.sips_start = self.settled + HOLD
        shares = [1.0 + rng.uniform(-0.2, 0.2) for _ in range(sips)]
        total = sum(shares)
        drunk, self.sip_levels = 0.0, []
        for share in shares:
            drunk += share / total
            self.sip_levels.append(SETTLED_LEVEL * max(0.0, 1 - drunk) if len(self.sip_levels) < sips - 1 else 0.0)
        before = [SETTLED_LEVEL] + self.sip_levels[:-1]
        # A sip lasts by how much it takes: the level never moves faster than the soft liquid edge can follow.
        self.sip_durations = [max(SIP_MIN, (start - end) * SIP_SECONDS_PER_LEVEL) for start, end in zip(before, self.sip_levels)]
        self.sip_durations[-1] += LAST_SIP_EXTRA
        self.sip_times, time = [], self.sips_start
        for duration in self.sip_durations:
            self.sip_times.append(time)
            time += duration + SIP_GAP
        self.duration = self.sip_times[-1] + self.sip_durations[-1] + EMPTY_END

    def level(self, time):
        if time < self.stream_down:
            return 0.0
        if time < self.pour_end:
            # Steady rise, slowing for the last bit like a bartender topping up. (Volume-true filling of an
            # apex-up cone crawls at the bottom and shoots up at the end: right, but it looks wrong.)
            progress = (time - self.stream_down) / POUR
            return FULL_LEVEL * (progress / 0.85 * 0.9 if progress < 0.85 else 0.9 + 0.1 * ease((progress - 0.85) / 0.15))
        # The head settles into beer under it: the top stays at the rim, the beer rises as the foam shrinks.
        level = FULL_TOP - self.settling_foam(time)
        for start, duration, target in zip(self.sip_times, self.sip_durations, self.sip_levels):
            if time >= start:
                level = lerp(level, target, ease((time - start) / duration))
        return level

    def settling_foam(self, time):
        # The full, tall head stands for FOAM_HOLD seconds before it starts to settle.
        settling = max(0.0, time - self.settle_start)
        return lerp(FOAM_POUR, FOAM_CAP, 1 - math.exp(-3 * settling / SETTLE))

    def foam(self, time):
        if time < self.stream_down:
            return 0.0
        if time < self.pour_end:
            return FOAM_POUR * ease((time - self.stream_down) / (POUR * 0.35))
        foam = self.settling_foam(time)
        for index, (start, duration) in enumerate(zip(self.sip_times, self.sip_durations)):
            if time >= start:
                after = max(FOAM_MIN, foam * FOAM_AFTER_SIP)
                if index == self.sips - 1:
                    after = 0.0
                foam = lerp(foam, after, ease((time - start) / duration))
        return foam

    def stream(self, time, surface):
        """(top, bottom) heights of the falling stream, or None."""
        if time < self.pour_start or time > self.pour_end + STREAM_TAIL:
            return None
        fall = min(1.0, (time - self.pour_start) / STREAM_FALL)
        bottom = max(surface, 1.0 - fall ** STREAM_FALL_POWER)
        top = STREAM_TOP if time <= self.pour_end else STREAM_TOP - ((time - self.pour_end) / STREAM_TAIL) ** 2
        return (top, bottom) if top > bottom else None

    def lacing(self, time):
        """(height, strength) rings left where the foam top stood when each sip began."""
        rings = []
        for start in self.sip_times:
            if time > start:
                height = min(FULL_TOP, self.level(start) + self.foam(start))
                rings.append((height, 0.9 * math.exp(-(time - start) / 9.0)))
        return rings


class Beer:
    def __init__(self, points):
        rng = random.Random(SEED)
        self.heights = normalized_heights(points)
        self.turns = angle_turns(points)
        self.radius_at = cone_radius_by_height(points, self.heights)
        self.positions = [(x, height, z) for (x, _, z), height in zip(points, self.heights)]
        self.glasses = [Glass(sips, rng) for sips in GLASSES]
        self.starts = [sum(glass.duration for glass in self.glasses[:index]) for index in range(len(self.glasses))]
        self.seconds = sum(glass.duration for glass in self.glasses)
        self.frames = round(self.seconds * FPS)
        time_cells = max(1, round(self.seconds / 6))
        self.shimmer = Noise3D(SHIMMER_CELLS[0], SHIMMER_CELLS[1], time_cells, rng)
        self.foam_noise = Noise3D(FOAM_CELLS[0], FOAM_CELLS[1], max(1, round(self.seconds / 10)), rng)
        self.time_cells = time_cells
        self.bubbles = self.bubble_schedule(rng)
        self.led_radius = [math.hypot(x, z) for x, _, z in points]
        self.bubble_column = [[index for index, turn in enumerate(self.turns)
                               if circular_turns(turn, column / BUBBLE_COLUMNS) < BUBBLE_SIDE_TURNS + 1 / BUBBLE_COLUMNS]
                              for column in range(BUBBLE_COLUMNS)]

    def bubble_schedule(self, rng):
        bubbles = []
        for site in BUBBLE_SITES:
            time = rng.uniform(0, BUBBLE_EVERY[1])
            while time < self.seconds:
                bubbles.append((time, site + rng.uniform(-0.015, 0.015), rng.uniform(0.85, 1.15)))
                time += rng.uniform(*BUBBLE_EVERY)
        return bubbles

    def glass_at(self, seconds):
        for glass, start in zip(self.glasses, self.starts):
            if seconds < start + glass.duration:
                return glass, seconds - start, start
        return self.glasses[-1], seconds - self.starts[-1], self.starts[-1]

    def empty(self, turn):
        glint = glow(circular_turns(turn, GLINT_TURN), 0.0, GLINT_WIDTH)
        return lerp_color(EMPTY_GLASS, GLASS_GLINT, glint)

    def beer(self, turn, height, level, phase):
        shade = height / level if level > 0 else 0.0
        color = lerp_color(BEER_BOTTOM, BEER_TOP, shade)
        light = BEER_PEAK * (1 - SHIMMER_DEPTH * self.shimmer.sample(turn * SHIMMER_CELLS[0], height * SHIMMER_CELLS[1],
                                                                       phase * self.time_cells))
        return tuple(channel * light for channel in color)

    def foam_color(self, turn, height, phase, churn):
        texture = self.foam_noise.sample(turn * FOAM_CELLS[0], height * FOAM_CELLS[1], phase * max(1, round(self.seconds / 10)))
        texture = min(1.0, texture + churn * 0.6)
        return lerp_color(FOAM_SHADE, FOAM_COLOR, 1 - FOAM_DEPTH + FOAM_DEPTH * texture + churn * 0.2)

    def stream_weight(self, index, stream, seconds):
        top, bottom = stream
        height = self.heights[index]
        if not bottom - STREAM_EDGE < height < top:
            return 0.0
        radius = max(0.05, self.radius_at(height))
        half_turns = STREAM_WIDTH / (2 * math.pi * radius)
        across = glow(circular_turns(self.turns[index], STREAM_TURN), half_turns * 0.5, half_turns + STREAM_EDGE / (2 * math.pi * radius))
        along = smoothstep(bottom - STREAM_EDGE * 0.3, bottom + STREAM_FRONT, height) * (1 - smoothstep(top - STREAM_FRONT, top, height))
        flow = 0.7 + 0.3 * math.sin(2 * math.pi * (height * STREAM_FLOW_CELLS + seconds * STREAM_FLOW_SPEED))
        return across * along * flow

    def bubble_weights(self, seconds, level):
        """Bubbles as chains of real LEDs: distance along the arc at each LED's own radius and in height, so a site
        lights LEDs wherever the tree's axis stands (it is off centre by ~0.1, and a point on an ideal cone ended up
        inside the tree on the left)."""
        weights = [0.0] * len(self.positions)
        for born, turn, speed in self.bubbles:
            age = seconds - born
            height = 0.02 + age * BUBBLE_SPEED * speed
            if age < 0 or height > level - 0.02:
                continue
            fade = smoothstep(0.0, 0.5, age) * (1 - smoothstep(level - BUBBLE_FADE_DEPTH, level - 0.02, height))
            for index in self.bubble_column[round(turn * BUBBLE_COLUMNS) % BUBBLE_COLUMNS]:
                rise = self.heights[index] - height
                if abs(rise) > BUBBLE_REACH:
                    continue
                arc = circular_turns(self.turns[index], turn) * 2 * math.pi * self.led_radius[index]
                distance = math.hypot(arc, rise)
                if distance < BUBBLE_REACH:
                    weights[index] = max(weights[index], fade * BUBBLE_LIGHT * glow(distance, BUBBLE_CORE, BUBBLE_REACH))
        return weights

    def frame(self, frame):
        seconds, phase = frame / FPS, frame / self.frames
        glass, time, _ = self.glass_at(seconds)
        level, foam = glass.level(time), glass.foam(time)
        top = min(FULL_TOP, level + foam)
        stream = glass.stream(time, top)
        rings = glass.lacing(time)
        bubbles = self.bubble_weights(seconds, level) if level > 0.05 else None
        impact = on_cone(STREAM_TURN, top, self.radius_at) if stream and stream[1] <= top + 0.01 else None
        colors = []
        for index, (turn, height) in enumerate(zip(self.turns, self.heights)):
            color = self.empty(turn)
            for ring_height, strength in rings:
                if height > top:
                    color = lerp_color(color, LACING_COLOR, strength * glow(abs(height - ring_height), 0.0, LACING_HALF_WIDTH))
            if height < top:
                churn = glow(math.dist(impact, self.positions[index]), 0.0, SPLASH_RADIUS) if impact else 0.0
                foam_color = self.foam_color(turn, height, phase, churn)
                beer_color = self.beer(turn, height, max(level, 0.01), phase)
                cream = smoothstep(level - CREAM_BAND, level + CREAM_BAND, height) if foam > 0.005 else 0.0
                inside = lerp_color(beer_color, foam_color, cream)
                color = lerp_color(color, inside, 1 - smoothstep(top - FOAM_EDGE, top, height))
            if bubbles and bubbles[index] > 0 and height < level:
                color = lerp_color(color, BUBBLE_COLOR, bubbles[index])
            if stream:
                weight = self.stream_weight(index, stream, seconds)
                if weight > 0:
                    color = lerp_color(color, STREAM_COLOR, weight)
            colors.append(color)
        return b"".join(to_bytes(color) for color in colors)


if __name__ == "__main__":
    beer = Beer(load_layout(sys.argv[1]))
    frames = [beer.frame(frame) for frame in range(beer.frames)]
    write_movie(sys.argv[2], frames)
    print(f"frames={len(frames)} bytes={sum(map(len, frames))} fps={FPS} seconds={beer.seconds:.1f}")
