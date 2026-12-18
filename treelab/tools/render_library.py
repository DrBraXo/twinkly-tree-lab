"""Render every hand-made effect for one tree's LED map, with an index.json the panel reads as a gallery.

Usage: python3 -m treelab.tools.render_library --layout layout.json --out library/ [--only beer,lotr] [--jobs 4]
Movies are made for this map: the same .bin on another tree puts the light in the wrong places.
"""
import argparse
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from treelab.effects.library import LIBRARY
from treelab.gallery.gallery_common import write_index

GROUP = "Библиотека"


def render(effect, layout_path, out_dir):
    movie = os.path.join(out_dir, f"{effect.effect_id}.bin")
    finished = subprocess.run([sys.executable, "-m", effect.module, layout_path, movie], capture_output=True, text=True)
    if finished.returncode != 0:
        return effect, f"failed: {finished.stderr.strip()[-300:]}"
    return effect, finished.stdout.strip() or "done"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--layout", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--only", help="comma-separated ids, e.g. beer,lotr")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    args = parser.parse_args()
    wanted = set(args.only.split(",")) if args.only else None
    effects = [effect for effect in LIBRARY if wanted is None or effect.effect_id in wanted]
    os.makedirs(args.out, exist_ok=True)
    rendered = []
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        for effect, outcome in pool.map(lambda effect: render(effect, args.layout, args.out), effects):
            print(f"{effect.effect_id}: {outcome}", flush=True)
            if not outcome.startswith("failed"):
                rendered.append(effect)
    write_index(args.out, [{"id": effect.effect_id, "movie_name": effect.movie_name, "title": effect.title,
                            "description": effect.description, "group": GROUP, "file": f"{effect.effect_id}.bin"}
                           for effect in rendered])
    if len(rendered) < len(effects):
        sys.exit("some effects failed, see above")


if __name__ == "__main__":
    main()
