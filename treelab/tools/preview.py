"""Render a movie as front/side dot views of the real LED layout for eyeballing.

Usage: python3 preview.py layout.json movie.bin out.png 0,30,60 [--screen-gamma]
--screen-gamma re-encodes LED (linear) values for a screen; use it for effects built from sRGB colors.
"""
import json
import sys

from PIL import Image, ImageDraw

from treelab.tree_kit import LED_GAMMA

SIZE = 220
DOT = 4
BACKGROUND = (12, 12, 16)


def led_to_screen(color):
    return tuple(round(255 * (channel / 255) ** (1 / LED_GAMMA)) for channel in color)


def draw_view(image, offset_x, points, colors, horizontal_axis):
    draw = ImageDraw.Draw(image)
    for point, color in sorted(zip(points, colors), key=lambda item: item[0][2 - horizontal_axis]):
        horizontal, vertical = point[horizontal_axis], point[1]
        cx = offset_x + (horizontal + 1) / 2 * (SIZE - 20) + 10
        cy = (1 - vertical) * (SIZE - 20) + 10
        draw.ellipse((cx - DOT, cy - DOT, cx + DOT, cy + DOT), fill=color)


def main(layout_path, movie_path, output_path, frame_indexes, screen_gamma):
    points = json.load(open(layout_path))
    movie = open(movie_path, "rb").read()
    frame_size = len(points) * 3
    image = Image.new("RGB", (SIZE * len(frame_indexes), SIZE * 2), BACKGROUND)
    for column, frame in enumerate(frame_indexes):
        chunk = movie[frame * frame_size:(frame + 1) * frame_size]
        colors = [tuple(chunk[i:i + 3]) for i in range(0, frame_size, 3)]
        if screen_gamma:
            colors = [led_to_screen(color) for color in colors]
        top = Image.new("RGB", (SIZE, SIZE), BACKGROUND)
        bottom = Image.new("RGB", (SIZE, SIZE), BACKGROUND)
        draw_view(top, 0, points, colors, horizontal_axis=0)
        draw_view(bottom, 0, points, colors, horizontal_axis=2)
        image.paste(top, (column * SIZE, 0))
        image.paste(bottom, (column * SIZE, SIZE))
    image.save(output_path)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3], [int(value) for value in sys.argv[4].split(",")],
         screen_gamma="--screen-gamma" in sys.argv[5:])
