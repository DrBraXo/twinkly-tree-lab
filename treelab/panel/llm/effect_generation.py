"""A wish in words to a saved tree effect: research, design, render in a child process, store.

Usage: python3 -m treelab.panel.llm.effect_generation --config trees.json <tree id> "пожелание"
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

from treelab.panel.llm.effect_designer import EXPECTED_COST_RUB, design, research
from treelab.panel.generated_store import GeneratedStore
from treelab.panel.llm.llm_gateway import Gateway
from treelab.panel.tree_service import generated_folder, load_config, load_trees

PACKAGE_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
RENDER_TIMEOUT_SECONDS = 900
WISH_LENGTH = (3, 500)


class GenerationError(RuntimeError):
    pass


def validate_wish(wish):
    wish = " ".join(str(wish or "").split())
    if not WISH_LENGTH[0] <= len(wish) <= WISH_LENGTH[1]:
        raise GenerationError(f"опиши эффект словами: от {WISH_LENGTH[0]} до {WISH_LENGTH[1]} символов")
    return wish


def render_movie(layout_path, spec):
    with tempfile.TemporaryDirectory() as work:
        spec_path, movie_path = os.path.join(work, "spec.json"), os.path.join(work, "movie.bin")
        with open(spec_path, "w") as spec_file:
            json.dump(spec, spec_file, ensure_ascii=False)
        environment = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [PACKAGE_ROOT, os.environ.get("PYTHONPATH")])))
        finished = subprocess.run([sys.executable, "-m", "treelab.engine.scene_renderer", layout_path, spec_path,
                                   movie_path], env=environment, capture_output=True, text=True,
                                  timeout=RENDER_TIMEOUT_SECONDS)
        if finished.returncode != 0:
            raise GenerationError(f"рендер упал: {finished.stderr.strip()[-400:]}")
        with open(movie_path, "rb") as movie_file:
            return movie_file.read()


def generate(gateway, tree, store, wish, step=lambda text: None):
    wish = validate_wish(wish)
    gateway.ensure_budget(EXPECTED_COST_RUB)
    step("ищу тему в интернете")
    notes, research_reply = research(gateway, wish)
    step("придумываю сцены")
    spec, design_cost = design(gateway, wish, notes)
    step("рисую кадры")
    movie = render_movie(tree.layout_path, spec)
    costs = {"research": research_reply.cost_rub, "design": design_cost}
    return store.save(wish, notes, research_reply.sources, spec, movie, costs)


def main():
    parser = argparse.ArgumentParser(description="Generate one effect from a wish in words, without the panel.")
    parser.add_argument("--config", required=True)
    parser.add_argument("tree_id")
    parser.add_argument("wish")
    args = parser.parse_args()
    config = load_config(args.config)
    if "llm" not in config:
        sys.exit("no llm section in the config: generation is off")
    tree = next(tree for tree in load_trees(args.config) if tree.tree_id == args.tree_id)
    store = GeneratedStore(generated_folder(args.config, tree.tree_id), tree.led_count)
    gateway = Gateway.from_config(config["llm"])
    meta = generate(gateway, tree, store, args.wish, step=lambda text: print("…", text, flush=True))
    print(json.dumps(meta, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
