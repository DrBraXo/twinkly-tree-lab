"""Rise to Ruins palette, measured 12.12 on the Steam store screenshots and the game's own tip clips.

grass, forest, mountains, water: the forest map set by hue on store screenshots 0, 1, 3, 8 (k-means);
grass is the green clusters, not the olive ones (checked on the tree: grass reads closer to green)
night: unlit ground and village lamps on the night screenshots 12-15
corruption: dead land and its crystals in res/video/tipCorruption; essence: the collector in tipEssence
monsters: the game's danger red (health bars, alerts); winter and weather: snow-cap and rain whites
Each band: (name, measured sRGB, peak, share of the white part kept). Rock and snow keep their white:
that lavender-grey is how RtR mountains look; grass, water and signals drop most of it.
"""
from treelab.tree_kit import palette_groups

SOURCES = (
    ("grass", (
        ("grass", (68, 145, 78), 150, 0.2),
        ("grass shade", (54, 126, 62), 110, 0.2),
        ("grass deep", (15, 107, 44), 90, 0.1),
        ("grass light", (96, 180, 102), 200, 0.3),
    )),
    ("forest", (
        ("canopy", (10, 79, 34), 70, 0.1),
        ("forest", (26, 64, 32), 50, 0.2),
        ("forest shadow", (9, 49, 16), 28, 0.1),
    )),
    ("mountains", (
        ("rock outline", (57, 51, 79), 30, 1.0),
        ("rock", (76, 68, 103), 48, 1.0),
        ("rock face", (99, 91, 132), 72, 1.0),
        ("rock light", (123, 120, 166), 100, 1.0),
        ("snow cap", (167, 174, 223), 160, 1.0),
    )),
    ("water", (
        ("deep water", (4, 104, 160), 140, 0.1),
        ("water", (15, 128, 182), 180, 0.15),
        ("shallows", (18, 168, 248), 225, 0.25),
    )),
    ("village", (
        ("roof", (103, 66, 18), 110, 0.3),
        ("wall", (146, 146, 172), 110, 1.0),
    )),
    ("night", (
        ("moonlight", (41, 65, 57), 26, 0.4),
        ("lamp", (246, 147, 52), 255, 0.1),
        ("lamp glow", (237, 202, 88), 230, 0.3),
    )),
    ("corruption", (
        ("dead land", (69, 60, 40), 60, 0.6),
        ("dead earth", (65, 48, 31), 45, 0.6),
        ("crystal", (148, 80, 127), 210, 0.15),
        ("crystal dark", (121, 49, 95), 130, 0.1),
    )),
    ("magic", (
        ("essence", (78, 197, 209), 230, 0.2),
        ("monster", (236, 3, 8), 230, 0.0),
        ("arrow", (237, 202, 88), 255, 0.6),
    )),
    ("winter", (
        ("snow", (202, 208, 232), 200, 1.0),
        ("frost", (167, 174, 223), 150, 1.0),
        ("ice", (93, 133, 182), 170, 0.6),
        ("rain", (93, 133, 182), 200, 0.5),
    )),
)

GROUPS, COLORS = palette_groups(SOURCES)

if __name__ == "__main__":
    for group, bands in GROUPS:
        print(f"{group}: " + "  ".join(f"{name} {color}" for name, color in bands))
