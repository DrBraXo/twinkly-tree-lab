"""Numbers to check a movie before uploading: color family shares, whiteness, smoothness, loop seam.

Usage: python3 measure.py layout.json movie.bin [movie2.bin ...]
Whiteness = smallest channel / largest channel per LED: 0 is a pure color, 1 is white.
"""
import sys

from treelab.tree_kit import load_layout

BYTES_PER_LED = 3
WHITISH = 0.3
DARK = 40
WHITE_BALANCE = 0.75


def family(red, green, blue):
    if max(red, green, blue) < DARK:
        return "dark"
    if min(red, green, blue) / max(red, green, blue) > WHITE_BALANCE:
        return "white"
    if blue >= red and blue > green:
        return "violet/blue"
    if blue > 40 and red > blue:
        return "pink"
    if red > 150 and green > 140:
        return "yellow"
    if red > 150:
        return "orange/amber"
    return "other"


def measure(path, led_count):
    data = open(path, "rb").read()
    size = led_count * BYTES_PER_LED
    frames = [data[offset:offset + size] for offset in range(0, len(data), size)]
    families, whiteness, whitish = {}, 0.0, 0
    for frame in frames:
        for offset in range(0, size, BYTES_PER_LED):
            color = frame[offset:offset + BYTES_PER_LED]
            name = family(*color)
            families[name] = families.get(name, 0) + 1
            if name != "dark":
                share = min(color) / max(color)
                whiteness += share
                whitish += share > WHITISH
    lit = sum(count for name, count in families.items() if name != "dark")
    total = sum(families.values())
    pairs = list(zip(frames, frames[1:] + frames[:1]))
    deltas = sorted(sum(abs(a - b) for a, b in zip(first, second)) / size for first, second in pairs)
    jumps = sorted(max(abs(a - b) for a, b in zip(first, second)) for first, second in pairs)
    seam = sum(abs(a - b) for a, b in zip(frames[-1], frames[0])) / size
    flash = deltas[-1] / max(deltas[len(deltas) // 2], 1e-9)
    print(path.rsplit("/", 1)[-1], f"frames={len(frames)}")
    print("  families:", ", ".join(f"{name} {100 * count / total:.1f}%" for name, count in sorted(families.items(), key=lambda item: -item[1])))
    print(f"  whiteness: mean {whiteness / lit:.3f}, whitish (>{WHITISH}) {100 * whitish / lit:.1f}% of lit")
    print(f"  smoothness: median delta {deltas[len(deltas) // 2]:.2f}, worst frame {deltas[-1]:.2f} ({flash:.1f}x median, whole-tree flash if >> 1), seam {seam:.2f}, max single-LED jump {jumps[-1]}")


if __name__ == "__main__":
    led_count = len(load_layout(sys.argv[1]))
    for movie_path in sys.argv[2:]:
        measure(movie_path, led_count)
