"""Generated effects of one tree on disk: generated/<id>/{movie.bin, spec.json, research.json, meta.json}."""
import json
import os
import re
import shutil
import time

from treelab.panel.tree_service import BYTES_PER_LED, Effect

EFFECT_ID = re.compile(r"^g[0-9]{14}$")

REFERENCE_CONTENT_TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


class GeneratedStore:
    def __init__(self, root, led_count):
        self.root = root
        self.led_count = led_count

    def _folder(self, effect_id):
        if not EFFECT_ID.match(effect_id):
            raise KeyError(effect_id)
        return os.path.join(self.root, effect_id)

    def save(self, wish, notes, sources, spec, movie, costs, reference=None, base=None):
        """reference: (picture bytes, extension) the effect was made from, kept next to it.
        base: {"id", "title", "movie_name"} when this is a new version of another effect; spec may then be None
        (a frame edit), and title/description come from base and the edit."""
        effect_id = time.strftime("g%Y%m%d%H%M%S")
        while os.path.exists(os.path.join(self.root, effect_id)):
            time.sleep(1)
            effect_id = time.strftime("g%Y%m%d%H%M%S")
        folder = self._folder(effect_id)
        os.makedirs(folder)
        with open(os.path.join(folder, "movie.bin"), "wb") as movie_file:
            movie_file.write(movie)
        if reference:
            with open(os.path.join(folder, f"reference.{reference[1]}"), "wb") as picture_file:
                picture_file.write(reference[0])
        version = self.next_version(base["id"]) if base else None
        if base:
            title = f"{base['title']} · v{version}"
            movie_name = f"{base['movie_name'][:10].strip()} v{version}"[:14]
            description = wish
        else:
            title, movie_name, description = spec["title"], spec["movie_name"], spec["description"]
        meta = {"id": effect_id, "wish": wish, "title": title, "movie_name": movie_name,
                "description": description, "created": time.strftime("%Y-%m-%d %H:%M"),
                "base": base["id"] if base else None, "version": version,
                "cost_rub": round(sum(costs.values()), 2), "costs_rub": costs, "sources": sources[:8],
                "research_summary": str(notes.get("summary", ""))[:600],
                "reference": f"reference.{reference[1]}" if reference else None}
        stored = {key: value for key, value in notes.items() if not str(value).startswith("data:image/")}
        files = (("spec.json", spec), ("research.json", stored), ("meta.json", meta))
        for name, data in (item for item in files if item[1] is not None):
            with open(os.path.join(folder, name), "w") as data_file:
                json.dump(data, data_file, ensure_ascii=False, indent=1)
        return meta

    def entries(self):
        """(Effect, meta) newest first; a half-written folder is skipped, never fatal."""
        if not os.path.isdir(self.root):
            return []
        result = []
        for effect_id in sorted(os.listdir(self.root), reverse=True):
            entry = self.entry(effect_id)
            if entry:
                result.append(entry)
        return result

    def entry(self, effect_id):
        try:
            folder = self._folder(effect_id)
            with open(os.path.join(folder, "meta.json")) as meta_file:
                meta = json.load(meta_file)
            path = os.path.join(folder, "movie.bin")
            frame_count = os.path.getsize(path) // (self.led_count * BYTES_PER_LED)
        except (KeyError, OSError, ValueError):
            return None
        spec_path = os.path.join(folder, "spec.json")
        effect = Effect(effect_id, meta["movie_name"], meta["title"], meta["description"], path, frame_count,
                        "Сгенерированные", spec_path if os.path.exists(spec_path) else None)
        return effect, meta

    def next_version(self, base_id):
        """The original is v1, so the first new version of an effect is v2."""
        versions = [meta.get("version") or 1 for _, meta in self.entries() if meta.get("base") == base_id]
        return max(versions, default=1) + 1

    def reference_path(self, effect_id):
        entry = self.entry(effect_id)
        name = entry[1].get("reference") if entry else None
        return os.path.join(self._folder(effect_id), name) if name else None

    def delete(self, effect_id):
        folder = self._folder(effect_id)
        if not os.path.isdir(folder):
            raise KeyError(effect_id)
        shutil.rmtree(folder)
