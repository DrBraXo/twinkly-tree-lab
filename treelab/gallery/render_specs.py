"""Gallery effects made as scene specs on our engine: render movies and keep the specs next to them.

Usage: python3 -m treelab.gallery.render_specs presets|matt_parker_2020|<specs.json> --layout layout.json --out DIR
Keeping the spec lets the panel's "new version" rebuild the scene, not only edit frames.
"""
import json
import os

from treelab.engine.effect_spec import normalize
from treelab.engine.scene_renderer import render
from treelab.gallery.gallery_common import gallery_arguments, write_index, write_movie_file

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLED = {"presets": ("presets_specs.json", "Пресеты"),
           "matt_parker_2020": ("matt_parker_2020_specs.json", "Matt Parker 2020")}


def main():
    args, points = gallery_arguments(__doc__.splitlines()[0], "presets, matt_parker_2020 or a path to a specs JSON")
    specs_path, group = BUNDLED.get(args.source, (args.source, "Specs"))
    with open(os.path.join(HERE, specs_path) if args.source in BUNDLED else specs_path, encoding="utf-8") as specs_file:
        items = json.load(specs_file)
    entries = []
    for item in items:
        spec = normalize(item["spec"])
        frames = render(spec, points)
        movie = write_movie_file(args.out, item["id"], frames)
        with open(os.path.join(args.out, f"{item['id']}.spec.json"), "w", encoding="utf-8") as spec_file:
            json.dump(spec, spec_file, ensure_ascii=False, indent=1)
        entries.append({"id": item["id"], "movie_name": item["movie_name"], "title": item["title"],
                        "description": item["description"], "group": group,
                        "file": movie, "spec": f"{item['id']}.spec.json"})
        print(f"{item['id']}: {len(frames)} frames", flush=True)
    write_index(args.out, entries)


if __name__ == "__main__":
    main()
