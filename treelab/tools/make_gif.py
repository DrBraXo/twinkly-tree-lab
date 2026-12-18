"""An animated GIF of a movie on the LED map, drawn like the panel's preview: the tree turns slowly, back LEDs dimmed.

Usage: python3 -m treelab.tools.make_gif --layout layout.json movie.bin out.gif [--start 0] [--seconds 6] [--width 300]
       [--step 2]   (--step 2 keeps every second frame: half the size, the slow turn still reads smooth)
Needs Pillow. LED values are linear, so they are gamma-encoded for the screen, as in the panel.
"""
import argparse
import math

from PIL import Image, ImageDraw

from treelab.tree_kit import LED_GAMMA, load_layout

FPS = 15
BYTES_PER_LED = 3
ROTATION_RADIANS_PER_SECOND = 0.35
BACK_DOT_ALPHA = 0.35
BACKGROUND = (7, 8, 11)
ASPECT = 4 / 3
MARGIN_SHARE = 40 / 600
DOT_SHARE = 9 / 600
SUPERSAMPLE = 2
PALETTE_SAMPLE_EVERY = 10
SCREEN_LEVEL = [round(255 * (value / 255) ** (1 / LED_GAMMA)) for value in range(256)]


def read_frames(path, led_count):
    with open(path, "rb") as movie_file:
        data = movie_file.read()
    frame_size = led_count * BYTES_PER_LED
    if not data or len(data) % frame_size:
        raise SystemExit(f"{path}: {len(data)} bytes is not a whole number of {led_count}-LED frames")
    return [data[offset:offset + frame_size] for offset in range(0, len(data), frame_size)]


def draw_frame(points, frame, seconds, width):
    size = (width * SUPERSAMPLE, round(width * ASPECT) * SUPERSAMPLE)
    margin, radius = MARGIN_SHARE * size[0], DOT_SHARE * size[0]
    heights = [y for _, y, _ in points]
    bottom, top = min(heights), max(heights)
    scale_y, scale_x = (size[1] - 2 * margin) / (top - bottom), (size[0] - 2 * margin) / 2
    angle = seconds * ROTATION_RADIANS_PER_SECOND
    cos, sin = math.cos(angle), math.sin(angle)
    projected = sorted(((-x * sin + z * cos, size[0] / 2 + (x * cos + z * sin) * scale_x,
                         size[1] - margin - (y - bottom) * scale_y, index) for index, (x, y, z) in enumerate(points)))
    image = Image.new("RGB", size, BACKGROUND)
    draw = ImageDraw.Draw(image)
    for depth, screen_x, screen_y, index in projected:
        color = [SCREEN_LEVEL[channel] for channel in frame[index * 3:index * 3 + 3]]
        if depth < 0:
            color = [round(background + (channel - background) * BACK_DOT_ALPHA)
                     for channel, background in zip(color, BACKGROUND)]
        draw.ellipse([screen_x - radius, screen_y - radius, screen_x + radius, screen_y + radius], fill=tuple(color))
    return image.resize((size[0] // SUPERSAMPLE, size[1] // SUPERSAMPLE), Image.LANCZOS)


def palette_from(images, every=PALETTE_SAMPLE_EVERY):
    """One palette for the whole GIF, taken from frames across it: colors that show up late are not lost."""
    sampled = images[::every]
    sheet = Image.new("RGB", (sampled[0].width * len(sampled), sampled[0].height))
    for position, image in enumerate(sampled):
        sheet.paste(image, (position * image.width, 0))
    return sheet.quantize(colors=255, method=Image.Quantize.MEDIANCUT)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--layout", required=True)
    parser.add_argument("movie")
    parser.add_argument("out")
    parser.add_argument("--start", type=float, default=0.0, help="seconds into the movie")
    parser.add_argument("--seconds", type=float, default=6.0)
    parser.add_argument("--width", type=int, default=300)
    parser.add_argument("--step", type=int, default=2, help="keep every n-th frame")
    args = parser.parse_args()
    points = load_layout(args.layout)
    frames = read_frames(args.movie, len(points))
    first = round(args.start * FPS)
    count = min(round(args.seconds * FPS), len(frames))
    images = [draw_frame(points, frames[(first + offset) % len(frames)], (first + offset) / FPS, args.width)
              for offset in range(0, count, max(1, args.step))]
    palette_source = palette_from(images)
    quantized = [image.quantize(palette=palette_source, dither=Image.Dither.NONE) for image in images]
    quantized[0].save(args.out, save_all=True, append_images=quantized[1:], duration=round(1000 * max(1, args.step) / FPS), loop=0,
                      optimize=True, disposal=1)
    print(f"{args.out}: {len(images)} frames from {args.start:.1f} s")


if __name__ == "__main__":
    main()
