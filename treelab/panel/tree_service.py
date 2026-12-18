"""Trees from trees.json and the panel's one action: wipe the tree's movie memory, upload one effect, play it."""
import json
import os
import socket
import threading
import time
import urllib.error
from dataclasses import dataclass
from typing import Optional, Tuple

from treelab.twinkly_client import TwinklyClient, TwinklyError

BYTES_PER_LED = 3
FPS = 15
MAX_FRAMES = 3382
MAX_MOVIE_NAME_LENGTH = 14
UNAUTHORIZED = 401
INSTALL_ATTEMPTS = 3
RESUMABLE_MODES = ("movie", "effect", "playlist", "color", "demo")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Effect:
    effect_id: str
    movie_name: str
    title: str
    description: str
    path: str
    frame_count: int
    group: str = "Библиотека"
    spec_path: Optional[str] = None
    native: Optional[int] = None

    @property
    def seconds(self):
        return self.frame_count / FPS

    def frames(self, led_count):
        data = open(self.path, "rb").read()
        frame_size = led_count * BYTES_PER_LED
        return [data[offset:offset + frame_size] for offset in range(0, len(data), frame_size)]


@dataclass(frozen=True)
class Tree:
    tree_id: str
    title: str
    host: Optional[str]
    note: str
    layout_path: Optional[str]
    led_count: int
    effects: Tuple[Effect, ...]

    def effect(self, effect_id):
        return next((effect for effect in self.effects if effect.effect_id == effect_id), None)


def load_config(config_path):
    with open(config_path, encoding="utf-8") as config_file:
        return json.load(config_file)


def load_trees(config_path):
    base = os.path.dirname(os.path.abspath(config_path))
    return tuple(_load_tree(base, entry) for entry in load_config(config_path)["trees"])


def generated_folder(config_path, tree_id):
    """Where the panel keeps effects made in its chat, next to the config."""
    return os.path.join(os.path.dirname(os.path.abspath(config_path)), "generated", tree_id)


def _load_tree(base, entry):
    if not entry.get("host"):
        return Tree(entry["id"], entry["title"], None, entry.get("note", ""), None, 0, ())
    layout_path = os.path.join(base, entry["layout"])
    with open(layout_path) as layout_file:
        led_count = len(json.load(layout_file))
    items = [(base, item) for item in entry.get("effects", [])]
    items += [item for gallery in entry.get("galleries", []) for item in _gallery_items(base, gallery)]
    effects = tuple(_load_effect(folder, led_count, item) for folder, item in items)
    return Tree(entry["id"], entry["title"], entry["host"], entry.get("note", ""), layout_path, led_count, effects)


def _gallery_items(base, relative_path):
    """(folder, item) for each effect in an importer's index file, whose paths are relative to the index itself;
    a missing or broken gallery is skipped, never fatal."""
    index_path = os.path.join(base, relative_path)
    folder = os.path.dirname(index_path)
    try:
        with open(index_path, encoding="utf-8") as gallery_file:
            items = json.load(gallery_file)
        return [(folder, item) for item in items if os.path.exists(os.path.join(folder, item["file"]))]
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"gallery {relative_path} skipped: {error!r}", flush=True)
        return []


def _load_effect(base, led_count, item):
    if item.get("native") is not None:
        return Effect(item["id"], "", item["title"], item["description"], "", 0, item.get("group", "Библиотека"),
                      None, int(item["native"]))
    path = os.path.join(base, item["file"])
    size = os.path.getsize(path)
    frame_size = led_count * BYTES_PER_LED
    if size % frame_size:
        raise ConfigError(f"{path}: {size} bytes is not a whole number of {led_count}-LED frames")
    frame_count = size // frame_size
    if frame_count > MAX_FRAMES:
        raise ConfigError(f"{path}: {frame_count} frames, the tree holds {MAX_FRAMES}")
    if len(item["movie_name"]) > MAX_MOVIE_NAME_LENGTH:
        raise ConfigError(f"{item['movie_name']!r}: the tree rejects movie names over {MAX_MOVIE_NAME_LENGTH} characters")
    spec_path = os.path.join(base, item["spec"]) if item.get("spec") else None
    return Effect(item["id"], item["movie_name"], item["title"], item["description"], path, frame_count,
                  item.get("group", "Библиотека"), spec_path)


def describe_failure(error):
    if isinstance(error, urllib.error.HTTPError):
        return f"ёлка ответила HTTP {error.code}"
    if isinstance(error, (urllib.error.URLError, socket.timeout, ConnectionError)):
        return "ёлка не отвечает (выключена или нет связи с её сетью)"
    if isinstance(error, TwinklyError):
        return f"ёлка отказала: {error}"
    return f"{type(error).__name__}: {error}"


class TreeLink:
    """One tree's xled conversation. Any new xled login revokes the previous token (a smart-home hub may log in
    too), so calls go one at a time, log in again on 401, and the install retries from the wipe."""

    def __init__(self, tree, store=None):
        self.tree = tree
        self.store = store
        self._client = TwinklyClient(tree.host)
        self._conversation = threading.Lock()
        self._job_guard = threading.Lock()
        self._job = {"status": "idle"}
        self._before_off = None

    def effects(self):
        """(Effect, generation meta or None): the library first, then generated ones newest first."""
        library = [(effect, None) for effect in self.tree.effects]
        return library + (self.store.entries() if self.store else [])

    def find_effect(self, effect_id):
        found = self.tree.effect(effect_id)
        if found or not self.store:
            return found
        entry = self.store.entry(effect_id)
        return entry[0] if entry else None

    def state(self):
        """Live state, or None while an install holds the tree (a page must not hang on a minute-long upload)."""
        if not self._conversation.acquire(blocking=False):
            return None
        try:
            return self._authorized(_read_state)
        finally:
            self._conversation.release()

    def set_power(self, turn_on):
        """Live state after the switch, or None while an install holds the tree. Off remembers what played,
        on brings it back; after a panel restart on plays a stored movie, with empty memory the built-in effects."""
        if self.job()["status"] == "running" or not self._conversation.acquire(blocking=False):
            return None
        try:
            return self._authorized(lambda client: self._switch(client, turn_on))
        finally:
            self._conversation.release()

    def _switch(self, client, turn_on):
        mode, movie_id = client.playing()
        if not turn_on and mode != "off":
            self._before_off = (mode, movie_id) if mode in RESUMABLE_MODES else None
            client.set_mode("off")
        elif turn_on and mode in ("off", "rt"):
            client.resume(self._before_off or _stored_picture(client))
        return _read_state(client)

    def job(self):
        with self._job_guard:
            return dict(self._job)

    def start_install(self, effect):
        with self._job_guard:
            if self._job["status"] == "running":
                return False
            self._job = _job_record("running", effect, "подготовка")
        threading.Thread(target=self._install, args=(effect,), daemon=True).start()
        return True

    def _authorized(self, action):
        if self._client.token is None:
            self._client.login()
        try:
            return action(self._client)
        except urllib.error.HTTPError as error:
            if error.code != UNAUTHORIZED:
                raise
            self._client.login()
            return action(self._client)

    def _set_step(self, effect, step):
        with self._job_guard:
            self._job = _job_record("running", effect, step)

    def _finish(self, effect, status, message):
        with self._job_guard:
            self._job = _job_record(status, effect, message)
        print(f"{self.tree.tree_id}: {effect.movie_name}: {status}: {message}", flush=True)

    def _install(self, effect):
        if effect.native is not None:
            try:
                self._install_native(effect)
                self._finish(effect, "done", "играет")
            except Exception as error:
                self._finish(effect, "error", describe_failure(error))
            return
        try:
            frames = effect.frames(self.tree.led_count)
        except OSError as error:
            self._finish(effect, "error", f"не прочитать файл эффекта: {error}")
            return
        for attempt in range(1, INSTALL_ATTEMPTS + 1):
            try:
                with self._conversation:
                    self._install_once(effect, frames)
                self._finish(effect, "done", "играет")
                return
            except urllib.error.HTTPError as error:
                if error.code != UNAUTHORIZED or attempt == INSTALL_ATTEMPTS:
                    self._finish(effect, "error", describe_failure(error))
                    return
                print(f"{self.tree.tree_id}: token revoked mid-install, attempt {attempt + 1}", flush=True)
            except Exception as error:
                self._finish(effect, "error", describe_failure(error))
                return

    def _install_native(self, effect):
        self._set_step(effect, "включаю встроенный эффект")
        with self._conversation:
            self._authorized(lambda client: client.show_effect(effect.native))

    def _install_once(self, effect, frames):
        client = self._client.login()
        self._set_step(effect, "очистка памяти ёлки")
        client.set_mode("effect")
        client.delete_all_movies()
        self._set_step(effect, "заливка эффекта")
        created = client.upload_movie(effect.movie_name, frames, FPS)
        self._set_step(effect, "запуск")
        client.play_movie(created["id"])


def _read_state(client):
    mode = client.get("led/mode")
    library = client.get("movies")
    return {
        "mode": mode["mode"],
        "current": mode.get("name") if mode["mode"] == "movie" else None,
        "effect": client.get("led/effects/current").get("preset_id") if mode["mode"] == "effect" else None,
        "movies": [movie["name"] for movie in library["movies"]],
        "free_frames": library["available_frames"],
    }


def _stored_picture(client):
    movies = client.get("movies")["movies"]
    if not movies:
        return "effect", None
    current = client.get("movies/current").get("id")
    known = {movie["id"] for movie in movies}
    return "movie", current if current in known else movies[0]["id"]


def _job_record(status, effect, message):
    return {"status": status, "effect": effect.effect_id, "title": effect.title, "message": message,
            "updated": time.time()}
