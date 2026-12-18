"""Home Screen icons for the panel pages: a cone of garland lights, each tree in its own colors.

Usage: python3 -m treelab.panel.make_icons   (writes static/icon-<id>.png and static/icon-<id>-512.png; needs Pillow)
"""
import os
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
BACKGROUND_TOP = (23, 26, 34)
BACKGROUND_BOTTOM = (13, 15, 20)
STAR_COLOR = (255, 214, 102)
TRUNK_COLOR = (92, 60, 40)
PALETTES = {
    "all": [(255, 82, 82), (102, 217, 120), (255, 214, 102), (120, 170, 255), (220, 120, 255)],
    "tree1": [(255, 70, 70), (90, 220, 120), (255, 214, 102), (255, 255, 235)],
    "tree2": [(176, 102, 255), (255, 196, 92), (255, 120, 210), (150, 120, 255)],
    "tree3": [(80, 170, 255), (220, 240, 255), (120, 220, 255), (255, 214, 102)],
    "tree4": [(255, 150, 60), (255, 90, 40), (255, 214, 102), (255, 240, 210)],
}
ROWS = 9
TREE_TOP = 0.2
TREE_BOTTOM = 0.8
TREE_HALF_WIDTH = 0.3
DOT_RADIUS = 0.028
GLOW_BLUR = 0.03
STAR_SCALE = 1.6
TRUNK_HALF_WIDTH = 0.04
TRUNK_GAP = 0.03
TRUNK_HEIGHT = 0.07
SIZES = ((180, ""), (512, "-512"))


def background(size):
    image = Image.new("RGB", (size, size))
    draw = ImageDraw.Draw(image)
    for row in range(size):
        share = row / (size - 1)
        color = tuple(round(top + (bottom - top) * share) for top, bottom in zip(BACKGROUND_TOP, BACKGROUND_BOTTOM))
        draw.line([(0, row), (size, row)], fill=color)
    return image


def light_positions():
    """(x, y) in 0..1: rows widening down the cone, lights staggered between rows."""
    positions = []
    for row in range(ROWS):
        share = (row + 1) / ROWS
        y = TREE_TOP + (TREE_BOTTOM - TREE_TOP) * share
        half_width = TREE_HALF_WIDTH * share
        count = row + 2
        offset = 0.5 if row % 2 else 0.0
        positions += [(0.5 - half_width + 2 * half_width * (index + offset) / (count - 1 + offset), y)
                      for index in range(count) if index + offset <= count - 1]
    return positions


def draw_icon(palette, size):
    lights = Image.new("RGB", (size, size))
    draw = ImageDraw.Draw(lights)
    positions = light_positions()
    colors = random.Random(size).choices(palette, k=len(positions))
    radius = DOT_RADIUS * size
    for (x, y), color in zip(positions, colors):
        draw.ellipse([x * size - radius, y * size - radius, x * size + radius, y * size + radius], fill=color)
    draw.regular_polygon((0.5 * size, TREE_TOP * size, STAR_SCALE * radius), 5, rotation=180, fill=STAR_COLOR)
    image = background(size)
    ImageDraw.Draw(image).rectangle([(0.5 - TRUNK_HALF_WIDTH) * size, (TREE_BOTTOM + TRUNK_GAP) * size,
                                     (0.5 + TRUNK_HALF_WIDTH) * size, (TREE_BOTTOM + TRUNK_GAP + TRUNK_HEIGHT) * size],
                                    fill=TRUNK_COLOR)
    glow = lights.filter(ImageFilter.GaussianBlur(GLOW_BLUR * size))
    for layer in (glow, glow, lights):
        image = ImageChops.screen(image, layer)
    return image


def main():
    for icon_id, palette in PALETTES.items():
        for size, suffix in SIZES:
            path = os.path.join(HERE, "static", f"icon-{icon_id}{suffix}.png")
            draw_icon(palette, size).save(path, optimize=True)
            print(path)


if __name__ == "__main__":
    main()
