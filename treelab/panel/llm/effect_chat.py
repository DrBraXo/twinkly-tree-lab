"""Chats that make effects: a new one from a wish, or a new version of an existing one ("make it faster").

New effect: questions if needed, research, a scene, a draft to preview and play, edits in words, save. The research
is kept, so edits cost only a design call and a render.
New version: the base effect's frames get edited (speed, colors, brightness, spin, reverse) or, when it has a scene
spec, the scene is rebuilt; edits pile up on the draft; saving files it as the next version of the original, which
stays as it was. One LLM turn runs at a time for the whole panel (money and the host's CPU); chats live in memory.
"""
import json
import os
import shutil
import threading
import time
import uuid

from treelab.panel.llm.effect_designer import (EXPECTED_COST_RUB, DesignError, colors_unsourced, converse, design, plan_edit,
                             research)
from treelab.panel.llm.effect_generation import GenerationError, render_movie, validate_wish
from treelab.engine.frame_edits import EditError, apply_edits, describe_edits, measure_palette, normalize_edits, split_frames
from treelab.panel.llm.llm_gateway import GatewayError
from treelab.panel.llm.reference_image import parse_reference
from treelab.tree_kit import load_layout
from treelab.panel.tree_service import BYTES_PER_LED, FPS, Effect

MAX_CHATS = 20
HISTORY_TURNS = 12
REFINE_RESERVE_RUB = 6


class ChatBusy(RuntimeError):
    pass


class Chat:
    def __init__(self, chat_id, link, drafts_root, base=None):
        self.chat_id, self.link = chat_id, link
        self.folder = os.path.join(drafts_root, chat_id)
        self.base = base
        self.messages = []
        self.brief = ""
        self.notes = None
        self.sources = []
        self.spec = base.get("spec") if base else None
        self.spec_matches_draft = False
        self.edit_log = []
        self.draft_title = ""
        self.draft_description = ""
        self.costs = {}
        self.draft_version = 0
        self.saved_id = None
        self.reference = None
        self.status, self.step = "idle", ""
        self.updated = time.time()

    @property
    def movie_path(self):
        return os.path.join(self.folder, "movie.bin")

    def reference_path(self):
        return os.path.join(self.folder, f"reference.{self.reference['extension']}") if self.reference else None

    def draft_movie_name(self):
        if self.base:
            return f"{self.base['movie_name'][:10].strip()} new"[:14]
        return self.spec["movie_name"] if self.spec else "draft"

    def frame_count(self):
        return os.path.getsize(self.movie_path) // (self.link.tree.led_count * BYTES_PER_LED)

    def draft_effect(self):
        if not self.draft_version:
            return None
        return Effect(f"draft_{self.chat_id}", self.draft_movie_name(), self.draft_title, self.draft_description,
                      self.movie_path, self.frame_count())

    def snapshot(self):
        draft = None
        if self.draft_version:
            scenes = [scene["name"] for scene in self.spec["scenes"]] if self.spec and self.spec_matches_draft else []
            draft = {"title": self.draft_title, "movie_name": self.draft_movie_name(),
                     "description": self.draft_description, "version": self.draft_version,
                     "seconds": round(self.frame_count() / FPS), "scenes": scenes, "sources": self.sources[:8]}
        reference = {"palette": self.reference["palette"]} if self.reference else None
        base = {"id": self.base["id"], "title": self.base["title"]} if self.base else None
        return {"id": self.chat_id, "tree": self.link.tree.tree_id, "messages": list(self.messages), "status": self.status,
                "step": self.step, "draft": draft, "cost_rub": round(sum(self.costs.values()), 2), "saved_id": self.saved_id,
                "reference": reference, "base": base}


def base_of(link, effect_id):
    """What a new-version chat needs to know about the effect; versions of versions point at the original."""
    effect = link.find_effect(effect_id)
    if effect is None or effect.native is not None:
        raise KeyError(effect_id)
    root_id = effect_id
    entry = link.store.entry(effect_id) if link.store else None
    if entry and entry[1].get("base"):
        root_id = entry[1]["base"]
    root = link.find_effect(root_id) or effect
    spec = None
    if effect.spec_path:
        try:
            with open(effect.spec_path) as spec_file:
                spec = json.load(spec_file)
        except (OSError, ValueError):
            spec = None
    return {"id": root_id, "title": root.title, "movie_name": root.movie_name, "description": effect.description,
            "path": effect.path, "spec": spec, "source_title": effect.title}


class ChatDesk:
    def __init__(self, gateway, drafts_root):
        self.gateway = gateway
        self.drafts_root = drafts_root
        self._chats = {}
        self._guard = threading.Lock()
        self._busy = False

    def create(self, link, base_effect_id=None):
        base = base_of(link, base_effect_id) if base_effect_id else None
        with self._guard:
            self._forget_oldest()
            chat = Chat(uuid.uuid4().hex[:12], link, self.drafts_root, base)
            if base:
                self._add(chat, "assistant", f"Делаем новую версию «{base['source_title']}», оригинал останется. Что поменять? "
                          "Например: другие цвета, быстрее, медленнее, ярче, вращение, задом наперёд"
                          + (", или что-то в самой сцене." if base["spec"] else "."), kind="info")
            self._chats[chat.chat_id] = chat
            return chat.snapshot()

    def snapshot(self, chat_id):
        with self._guard:
            return self._chat(chat_id).snapshot()

    def draft_effect(self, chat_id):
        with self._guard:
            return self._chat(chat_id).draft_effect()

    def reference(self, chat_id):
        """(path, extension) of the chat's picture, or None."""
        with self._guard:
            chat = self._chat(chat_id)
            return (chat.reference_path(), chat.reference["extension"]) if chat.reference else None

    def send(self, chat_id, text, generate_now=False, image=None, palette=None):
        """Starts one turn in the background; wish, picture and budget problems are reported right away."""
        reference = parse_reference(image, palette)
        if reference and not text:
            text = "Сделай эффект по вайбу этой картинки"
        text = validate_wish(text) if text or not generate_now else ""
        self.gateway.ensure_budget(REFINE_RESERVE_RUB)
        with self._guard:
            chat = self._chat(chat_id)
            if self._busy:
                raise ChatBusy("ИИ ещё занят другим запросом")
            if generate_now and not text and not any(role == "user" for role, _, _ in self._history(chat)):
                raise GenerationError("сначала опиши, какой эффект нужен")
            self._busy = True
            if reference:
                self._attach(chat, reference)
            if text:
                self._add(chat, "user", text, image=bool(reference))
            chat.status, chat.step = "working", "думаю"
        threading.Thread(target=self._turn, args=(chat, generate_now), daemon=True).start()
        return self.snapshot(chat_id)

    def save(self, chat_id):
        with self._guard:
            chat = self._chat(chat_id)
            if not chat.draft_version or chat.status == "working":
                raise GenerationError("сохранять пока нечего")
            if chat.saved_id:
                return chat.snapshot()
            with open(chat.movie_path, "rb") as movie_file:
                movie = movie_file.read()
            picture = (chat.reference["data"], chat.reference["extension"]) if chat.reference else None
            spec = chat.spec if chat.spec_matches_draft else None
            if chat.base:
                wish = "; ".join(chat.edit_log) or chat.brief
                meta = chat.link.store.save(wish, chat.notes or {}, chat.sources, spec, movie, dict(chat.costs),
                                            reference=picture, base=chat.base)
            else:
                meta = chat.link.store.save(chat.brief, chat.notes or {}, chat.sources, chat.spec, movie,
                                            dict(chat.costs), reference=picture)
            chat.saved_id = meta["id"]
            where = f"рядом с «{chat.base['title']}»" if chat.base else "в библиотеку"
            self._add(chat, "assistant", f"Сохранил «{meta['title']}» {where}.", kind="info")
            return chat.snapshot()

    def _chat(self, chat_id):
        chat = self._chats.get(chat_id)
        if chat is None:
            raise KeyError(chat_id)
        return chat

    def _forget_oldest(self):
        while len(self._chats) >= MAX_CHATS:
            oldest = min(self._chats.values(), key=lambda chat: chat.updated)
            if oldest.status == "working":
                break
            shutil.rmtree(oldest.folder, ignore_errors=True)
            del self._chats[oldest.chat_id]

    @staticmethod
    def _attach(chat, reference):
        os.makedirs(chat.folder, exist_ok=True)
        if chat.reference:
            os.remove(chat.reference_path())
        chat.reference = reference
        with open(chat.reference_path(), "wb") as picture_file:
            picture_file.write(reference["data"])

    @staticmethod
    def _history(chat):
        return [(message["role"], message["text"], message["kind"]) for message in chat.messages]

    def _add(self, chat, role, text, kind="text", **extra):
        chat.messages = chat.messages + [dict({"role": role, "text": text, "kind": kind, "time": time.time()}, **extra)]
        chat.updated = time.time()

    def _set(self, chat, **changes):
        with self._guard:
            for key, value in changes.items():
                setattr(chat, key, value)
            chat.updated = time.time()

    def _cost(self, chat, purpose, rubles):
        with self._guard:
            chat.costs = dict(chat.costs, **{purpose: round(chat.costs.get(purpose, 0.0) + rubles, 2)})

    def _turn(self, chat, generate_now):
        try:
            if chat.base:
                self._edit_turn(chat)
            elif generate_now:
                self._generate(chat, self._brief_from_user(chat))
            else:
                history = [(role, text) for role, text, kind in self._history(chat) if kind != "error"][-HISTORY_TURNS:]
                reply, action, brief, cost = converse(self.gateway, history, chat.draft_version > 0, chat.reference)
                self._cost(chat, "chat", cost)
                with self._guard:
                    self._add(chat, "assistant", reply, kind="question" if action == "ask" else "text")
                if action == "generate":
                    self._generate(chat, brief or self._brief_from_user(chat))
                elif action == "refine":
                    self._refine(chat, brief)
        except (GatewayError, DesignError, GenerationError, EditError) as error:
            if isinstance(error, DesignError):
                self._cost(chat, "design", error.cost_rub)
            with self._guard:
                self._add(chat, "assistant", f"Не вышло: {error}", kind="error")
            print(f"chat {chat.chat_id}: {error}", flush=True)
        except Exception as error:
            with self._guard:
                self._add(chat, "assistant", f"Сломалось: {type(error).__name__}: {error}", kind="error")
            print(f"chat {chat.chat_id} crashed: {error!r}", flush=True)
        finally:
            with self._guard:
                chat.status, chat.step = "idle", ""
                self._busy = False

    def _brief_from_user(self, chat):
        return " ".join(text for role, text, _ in self._history(chat) if role == "user")[-1500:]

    def _generate(self, chat, brief):
        self.gateway.ensure_budget(EXPECTED_COST_RUB)
        self._set(chat, brief=brief, step="ищу тему в интернете")
        notes, reply = research(self.gateway, brief, chat.reference)
        self._cost(chat, "research", reply.cost_rub)
        self._set(chat, notes=notes, sources=reply.sources, step="придумываю сцены")
        spec, cost = design(self.gateway, brief, notes, reference=chat.reference)
        self._cost(chat, "design", cost)
        self._draw(chat, spec, "Готов черновик", warn_colors=colors_unsourced(notes, chat.reference))

    def _refine(self, chat, feedback):
        self._set(chat, step="переделываю сцены")
        spec, cost = design(self.gateway, chat.brief or feedback, chat.notes or {}, previous_spec=chat.spec,
                            feedback=feedback, reference=chat.reference)
        self._cost(chat, "design", cost)
        self._draw(chat, spec, "Поправил черновик", warn_colors=colors_unsourced(chat.notes or {}, chat.reference))

    def _draw(self, chat, spec, headline, warn_colors=False):
        self._set(chat, step="рисую кадры (пара минут)")
        movie = render_movie(chat.link.tree.layout_path, spec)
        self._write_draft(chat, movie)
        with self._guard:
            chat.spec = spec
            chat.spec_matches_draft = True
            chat.draft_title = f"{chat.base['title']} · новая версия" if chat.base else spec["title"]
            chat.draft_description = spec["description"]
            chat.draft_version += 1
            chat.saved_id = None
            scenes = ", ".join(scene["name"] for scene in spec["scenes"])
            warning = (" Фирменных цветов не нашёл ни в поиске, ни на сайте — подобрал на глаз. Пришли логотип или скрин,"
                       " перекрашу." if warn_colors else "")
            self._add(chat, "assistant", f"{headline}: «{spec['title']}». {spec['description']} Сцены: {scenes}.{warning}",
                      kind="draft", version=chat.draft_version, cost_rub=round(sum(chat.costs.values()), 2))

    def _write_draft(self, chat, movie):
        os.makedirs(chat.folder, exist_ok=True)
        with open(chat.movie_path + ".part", "wb") as movie_file:
            movie_file.write(movie)
        os.replace(chat.movie_path + ".part", chat.movie_path)

    def _current_frames(self, chat):
        path = chat.movie_path if chat.draft_version else chat.base["path"]
        with open(path, "rb") as movie_file:
            return split_frames(movie_file.read(), chat.link.tree.led_count)

    def _edit_turn(self, chat):
        self._set(chat, step="смотрю на эффект")
        frames = self._current_frames(chat)
        palette = measure_palette(frames)
        info = {"title": chat.base["title"], "description": chat.base["description"],
                "seconds": round(len(frames) / FPS), "has_spec": chat.base["spec"] is not None,
                "has_draft": chat.draft_version > 0, "edits_so_far": chat.edit_log,
                "palette": [{"hex": color["hex"], "share": color["share"]} for color in palette]}
        history = [(role, text) for role, text, kind in self._history(chat) if kind not in ("error", "info")][-HISTORY_TURNS:]
        reply, action, edits, feedback, cost = plan_edit(self.gateway, history, info)
        self._cost(chat, "edit", cost)
        with self._guard:
            self._add(chat, "assistant", reply, kind="question" if action == "ask" else "text")
        if action == "edit":
            plan = normalize_edits(edits, palette)
            self._set(chat, step="правлю кадры")
            edited = apply_edits(frames, plan, load_layout(chat.link.tree.layout_path))
            self._write_draft(chat, b"".join(edited))
            summary = describe_edits(plan)
            with self._guard:
                chat.edit_log = chat.edit_log + [summary]
                chat.spec_matches_draft = False
                chat.draft_title = f"{chat.base['title']} · новая версия"
                chat.draft_description = "; ".join(chat.edit_log)
                chat.draft_version += 1
                chat.saved_id = None
                self._add(chat, "assistant", f"Готов черновик: {summary}. {len(edited) / FPS:.0f} с.", kind="draft",
                          version=chat.draft_version, cost_rub=round(sum(chat.costs.values()), 2))
        elif action == "respec":
            chat.brief = chat.brief or chat.base["description"]
            with self._guard:
                chat.edit_log = chat.edit_log + [feedback]
            self._refine(chat, feedback)
