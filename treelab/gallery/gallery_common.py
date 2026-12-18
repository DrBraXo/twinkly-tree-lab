"""Shared by the gallery importers: a length cap, the command line and the index file the panel reads."""
import argparse
import json
import os

from treelab.engine.frame_edits import close_loop
from treelab.tree_kit import load_layout

MAX_GALLERY_FRAMES = 1800
INDEX_NAME = "index.json"


def cap_length(frames):
    """Two minutes at most: a longer movie is a slow upload; a cut one is crossfaded into a loop."""
    if len(frames) <= MAX_GALLERY_FRAMES:
        return frames
    return close_loop(frames[:MAX_GALLERY_FRAMES])


def gallery_arguments(description, source_help=None):
    """--layout and --out for every importer, plus the source (a checkout or a bundled spec set) when it needs one."""
    parser = argparse.ArgumentParser(description=description)
    if source_help:
        parser.add_argument("source", help=source_help)
    parser.add_argument("--layout", required=True, help="the tree's LED map, from treelab.tools.capture_layout")
    parser.add_argument("--out", required=True, help="folder for the movies and index.json")
    args = parser.parse_args()
    return args, load_layout(args.layout)


def write_movie_file(out_dir, effect_id, frames):
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, f"{effect_id}.bin"), "wb") as movie_file:
        movie_file.write(b"".join(frames))
    return f"{effect_id}.bin"


def write_index(out_dir, entries):
    """Paths in the index are relative to its folder, so a gallery folder can be moved as a whole."""
    with open(os.path.join(out_dir, INDEX_NAME), "w", encoding="utf-8") as index_file:
        json.dump(entries, index_file, ensure_ascii=False, indent=1)
    print(f"{len(entries)} effects, index: {os.path.join(out_dir, INDEX_NAME)}", flush=True)
