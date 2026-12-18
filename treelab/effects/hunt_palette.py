"""Hunt: Showdown palette, measured on reference gameplay screenshots.

dark sight: bounty Dark Sight, grey world and fire-orange hunters (median-cut + brightest fire pixels)
clue: Dark Sight on a clue, blue wash and cold-white sparks
bayou: daytime, hazy white sky, canvas, sand, mud
blood: health bar red on grey
Each band: (name, measured sRGB, peak, share of the white part kept). Fire and clue blue are saturated
in the game, so they drop the white part; the world keeps it, that grey is the Hunt look.
"""
from treelab.tree_kit import palette_groups

SOURCES = (
    ("dark sight", (
        ("ash", (50, 43, 41), 40, 1.0),
        ("ember", (96, 49, 32), 120, 0.0),
        ("flame", (148, 63, 26), 220, 0.0),
        ("amber", (184, 126, 29), 240, 0.0),
        ("core", (201, 151, 42), 255, 0.0),
    )),
    ("clue", (
        ("navy", (29, 39, 47), 45, 1.0),
        ("deep teal", (45, 82, 102), 110, 0.5),
        ("clue blue", (48, 146, 205), 230, 0.3),
        ("spark", (148, 217, 241), 255, 1.0),
    )),
    ("bayou", (
        ("dark mud", (74, 55, 44), 60, 1.0),
        ("mud", (114, 92, 68), 100, 1.0),
        ("canvas", (173, 150, 114), 150, 1.0),
        ("sand", (215, 186, 124), 190, 1.0),
        ("haze", (242, 239, 242), 210, 1.0),
    )),
    ("blood", (
        ("dried", (125, 2, 2), 90, 0.0),
        ("blood", (125, 2, 2), 200, 0.0),
        ("ash", (50, 43, 41), 40, 1.0),
    )),
)


GROUPS, COLORS = palette_groups(SOURCES)
