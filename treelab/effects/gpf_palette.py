"""ISU Figure Skating Grand Prix Final Chongqing 2026 palette, measured 11.12 on isu-skating.com.

logo: the event logo (pair of skaters, blade swirls), k-means over the opaque pixels
hero: the event page header, violet sky over a neon Chongqing skyline
Each band: (name, measured sRGB, peak, share of the white part kept). The brand colors are mostly
saturated; periwinkle and lavender keep part of their white, that pale tint is what makes them ISU blue.
"""
from treelab.tree_kit import palette_groups

SOURCES = (
    ("arena", (
        ("indigo", (44, 10, 94), 70, 0.0),
        ("violet", (63, 13, 126), 120, 0.0),
        ("ice", (246, 247, 255), 200, 1.0),
    )),
    ("skaters", (
        ("periwinkle", (99, 125, 255), 255, 0.35),
        ("lavender", (139, 156, 254), 220, 0.6),
        ("magenta", (247, 7, 175), 255, 0.0),
    )),
    ("neon city", (
        ("neon blue", (99, 92, 210), 230, 0.3),
        ("neon pink", (189, 56, 184), 230, 0.2),
        ("pale lilac", (216, 200, 238), 210, 0.8),
    )),
)


GROUPS, COLORS = palette_groups(SOURCES)
