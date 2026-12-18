"""Web panel for Twinkly trees: play a ready effect (the tree's memory is wiped first), switch the tree on and off,
and, only when the config has an "llm" section, make new effects from a wish in words.

Usage: python3 -m treelab.panel.server --config trees.json [--port 8090]
Files are served only by id; no path from a URL ever reaches the disk. There is no login: keep it on a home network.
"""
import argparse
import json
import os
import re
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from treelab.panel.generated_store import REFERENCE_CONTENT_TYPES, GeneratedStore
from treelab.panel.pages import ALL_TREES_ICON, manifest, page_html, tree_icon
from treelab.panel.tree_service import TreeLink, describe_failure, generated_folder, load_config, load_trees

DEFAULT_PORT = 8090
HERE = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(HERE, "static")
INDEX_PATH = os.path.join(STATIC_DIR, "index.html")
ICON_CACHE_SECONDS = 86400
MAX_BODY_BYTES = 4096
MAX_MESSAGE_BYTES = 2_200_000
MOVIE_CACHE_SECONDS = 3600
TREE_ROUTE = re.compile(r"^/api/trees/([a-z0-9_]+)/(state|job|play|power|layout|chats)$")
CHAT_ROUTE = re.compile(r"^/api/chats/([0-9a-f]{12})(?:/(messages|save|play|movie|image))?$")
EFFECT_ROUTE = re.compile(r"^/api/trees/([a-z0-9_]+)/effects/([a-z0-9_]+)(/movie|/reference)?$")
TREE_PAGE_ROUTE = re.compile(r"^/([a-z0-9_]+)/?$")
MANIFEST_ROUTE = re.compile(r"^/manifest(?:/([a-z0-9_]+))?\.json$")
ICON_ROUTE = re.compile(r"^/static/(icon-[a-z0-9_]+(?:-512)?\.png)$")


def effect_summary(effect, meta):
    summary = {"id": effect.effect_id, "movie_name": effect.movie_name, "title": effect.title,
               "description": effect.description, "seconds": effect.seconds, "generated": meta is not None,
               "group": effect.group, "has_spec": effect.spec_path is not None, "native": effect.native,
               "base": (meta or {}).get("base"), "version": (meta or {}).get("version")}
    if meta:
        summary.update({key: meta.get(key) for key in ("wish", "created", "cost_rub", "sources", "research_summary")})
        summary["reference"] = bool(meta.get("reference"))
    return summary


def tree_summary(link):
    tree = link.tree
    return {"id": tree.tree_id, "title": tree.title, "connected": tree.host is not None, "note": tree.note,
            "effects": [effect_summary(effect, meta) for effect, meta in link.effects()], "job": link.job()}


def make_handler(links, chat_service):
    """chat_service: the optional LLM chat (treelab.panel.llm.service.ChatService) or None."""
    chats = chat_service.desk if chat_service else None
    icons = {tree_id: tree_icon(position) for position, tree_id in enumerate(links)}

    class PanelHandler(BaseHTTPRequestHandler):
        server_version = "TwinklyPanel/2"

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                self._send_page(None)
            elif MANIFEST_ROUTE.match(path):
                self._send_manifest(MANIFEST_ROUTE.match(path).group(1))
            elif ICON_ROUTE.match(path):
                self._send_icon(ICON_ROUTE.match(path).group(1))
            elif path == "/api/trees":
                self._send_json(HTTPStatus.OK, [tree_summary(link) for link in links.values()])
            elif CHAT_ROUTE.match(path) and CHAT_ROUTE.match(path).group(2) in (None, "movie", "image"):
                if self._chat_enabled():
                    self._get_chat(*CHAT_ROUTE.match(path).groups())
            elif path == "/api/budget":
                self._send_json(HTTPStatus.OK, chat_service.budget() if chat_service else {"enabled": False})
            elif EFFECT_ROUTE.match(path) and EFFECT_ROUTE.match(path).group(3):
                self._get_effect_file(*EFFECT_ROUTE.match(path).groups())
            elif TREE_ROUTE.match(path):
                self._get_tree_resource(*TREE_ROUTE.match(path).groups())
            elif TREE_PAGE_ROUTE.match(path) and TREE_PAGE_ROUTE.match(path).group(1) in links:
                self._send_page(links[TREE_PAGE_ROUTE.match(path).group(1)].tree)
            else:
                self._send_error(HTTPStatus.NOT_FOUND, "нет такого адреса")

        def do_POST(self):
            chat_match = CHAT_ROUTE.match(self.path)
            if chat_match and chat_match.group(2) in ("messages", "save", "play"):
                if chat_match.group(2) != "messages" or not chats:
                    self._discard_body()
                if self._chat_enabled():
                    self._post_chat(*chat_match.groups())
                return
            match = TREE_ROUTE.match(self.path)
            if not match or match.group(2) not in ("play", "power", "chats"):
                self._discard_body()
                self._send_error(HTTPStatus.NOT_FOUND, "нет такого адреса")
                return
            link = self._connected_link(match.group(1))
            if link is None:
                return
            if match.group(2) == "chats":
                if chats is None:
                    self._discard_body()
                if self._chat_enabled():
                    self._create_chat(link)
                return
            body = self._read_json_body()
            if body is None:
                return
            if match.group(2) == "power":
                self._power(link, body)
            else:
                self._play(link, body)

        def do_DELETE(self):
            match = EFFECT_ROUTE.match(self.path)
            link = self._connected_link(match.group(1)) if match and not match.group(3) else None
            if not match or match.group(3):
                self._send_error(HTTPStatus.NOT_FOUND, "нет такого адреса")
            elif link is None:
                return
            elif link.tree.effect(match.group(2)) is not None:
                self._send_error(HTTPStatus.FORBIDDEN, "готовые эффекты из библиотеки не удаляются")
            else:
                try:
                    link.store.delete(match.group(2))
                except KeyError:
                    self._send_error(HTTPStatus.NOT_FOUND, "нет такого эффекта")
                    return
                except OSError as error:
                    self.log_message("delete %s failed: %r", match.group(2), error)
                    self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, "не удалось удалить")
                    return
                self.log_message("deleted generated effect %s", match.group(2))
                self._send_json(HTTPStatus.OK, {"deleted": match.group(2)})

        def _send_page(self, tree):
            """/ shows every tree; /<tree id> pins one, titled for its Home Screen shortcut."""
            try:
                with open(INDEX_PATH, encoding="utf-8") as page_file:
                    page = page_html(page_file.read(), tree and tree.tree_id, tree and tree.title,
                                     icons[tree.tree_id] if tree else ALL_TREES_ICON)
            except (OSError, ValueError) as error:
                self.log_message("index page broken: %r", error)
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, "страница панели не собралась")
                return
            self._send_bytes(HTTPStatus.OK, page.encode(), "text/html; charset=utf-8", cache_seconds=0)

        def _send_manifest(self, tree_id):
            if tree_id is not None and tree_id not in links:
                self._send_error(HTTPStatus.NOT_FOUND, "нет такой ёлки")
                return
            tree = links[tree_id].tree if tree_id else None
            data = manifest(tree_id, tree and tree.title, icons[tree_id] if tree_id else ALL_TREES_ICON)
            self._send_bytes(HTTPStatus.OK, json.dumps(data, ensure_ascii=False).encode(),
                             "application/manifest+json; charset=utf-8", cache_seconds=0)

        def _send_icon(self, name):
            path = os.path.join(STATIC_DIR, name)
            if not os.path.isfile(path):
                self._send_error(HTTPStatus.NOT_FOUND, "нет такой иконки")
                return
            self._send_file(path, "image/png", ICON_CACHE_SECONDS)

        def _create_chat(self, link):
            """Empty body: a chat for a new effect; {"base": id}: a chat for a new version of that effect."""
            base_id = None
            if int(self.headers.get("Content-Length") or 0) > 0:
                body = self._read_json_body()
                if body is None:
                    return
                base_id = str(body.get("base") or "") or None
            try:
                self._send_json(HTTPStatus.CREATED, chats.create(link, base_id))
            except KeyError:
                self._send_error(HTTPStatus.NOT_FOUND, "нет такого эффекта")

        def _play(self, link, body):
            effect = link.find_effect(str(body.get("effect", "")))
            if effect is None:
                self._send_error(HTTPStatus.NOT_FOUND, "нет такого эффекта")
            elif not link.start_install(effect):
                self._send_error(HTTPStatus.CONFLICT, "ёлка ещё занята предыдущей заливкой")
            else:
                self.log_message("install %s on %s", effect.movie_name, link.tree.tree_id)
                self._send_json(HTTPStatus.ACCEPTED, link.job())

        def _power(self, link, body):
            """{"on": true|false}: the live state after the switch."""
            turn_on = body.get("on")
            if not isinstance(turn_on, bool):
                self._send_error(HTTPStatus.BAD_REQUEST, "нужно {\"on\": true или false}")
                return
            try:
                state = link.set_power(turn_on)
            except Exception as error:
                self.log_message("power of %s failed: %r", link.tree.tree_id, error)
                self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, describe_failure(error))
                return
            if state is None:
                self._send_error(HTTPStatus.CONFLICT, "ёлка занята заливкой")
                return
            self.log_message("power %s on %s", "on" if turn_on else "off", link.tree.tree_id)
            self._send_json(HTTPStatus.OK, state)

        def _get_chat(self, chat_id, resource):
            try:
                if resource == "image":
                    picture = chats.reference(chat_id)
                    if picture is None:
                        self._send_error(HTTPStatus.NOT_FOUND, "картинки нет")
                    else:
                        self._send_file(picture[0], REFERENCE_CONTENT_TYPES[picture[1]], cache_seconds=0)
                    return
                if resource == "movie":
                    effect = chats.draft_effect(chat_id)
                    if effect is None:
                        self._send_error(HTTPStatus.NOT_FOUND, "черновика ещё нет")
                    else:
                        self._send_file(effect.path, "application/octet-stream", cache_seconds=0)
                    return
                self._send_json(HTTPStatus.OK, chats.snapshot(chat_id))
            except KeyError:
                self._send_error(HTTPStatus.NOT_FOUND, "чат не найден (панель перезапускалась?)")

        def _post_chat(self, chat_id, action):
            try:
                if action == "save":
                    self._send_json(HTTPStatus.OK, chats.save(chat_id))
                elif action == "play":
                    self._play_draft(chat_id)
                else:
                    body = self._read_json_body(MAX_MESSAGE_BYTES)
                    if body is not None:
                        snapshot = chats.send(chat_id, body.get("text"), generate_now=bool(body.get("generate_now")),
                                              image=body.get("image"), palette=body.get("palette"))
                        self._send_json(HTTPStatus.ACCEPTED, snapshot)
            except KeyError:
                self._send_error(HTTPStatus.NOT_FOUND, "чат не найден (панель перезапускалась?)")
            except OSError as error:
                self.log_message("chat %s %s failed: %r", chat_id, action, error)
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, "не удалось записать файл")
            except Exception as error:
                status = chat_service.error_status(error)
                if status is None:
                    raise
                self._send_error(status, str(error))

        def _chat_enabled(self):
            if chats is None:
                self._send_error(HTTPStatus.NOT_FOUND, "генерация эффектов выключена: в конфиге нет секции llm")
            return chats is not None

        def _play_draft(self, chat_id):
            snapshot = chats.snapshot(chat_id)
            effect = chats.draft_effect(chat_id)
            link = links.get(snapshot["tree"])
            if effect is None or link is None:
                self._send_error(HTTPStatus.NOT_FOUND, "черновика ещё нет")
            elif not link.start_install(effect):
                self._send_error(HTTPStatus.CONFLICT, "ёлка ещё занята предыдущей заливкой")
            else:
                self.log_message("install draft %s on %s", effect.movie_name, link.tree.tree_id)
                self._send_json(HTTPStatus.ACCEPTED, link.job())

        def _get_tree_resource(self, tree_id, resource):
            link = self._connected_link(tree_id)
            if link is None:
                return
            if resource == "job":
                self._send_json(HTTPStatus.OK, link.job())
            elif resource == "layout":
                self._send_file(link.tree.layout_path, "application/json", MOVIE_CACHE_SECONDS)
            elif resource == "state":
                self._get_state(link)
            else:
                self._send_error(HTTPStatus.METHOD_NOT_ALLOWED, "только POST")

        def _get_state(self, link):
            try:
                state = link.state()
            except Exception as error:
                self.log_message("state of %s failed: %r", link.tree.tree_id, error)
                self._send_error(HTTPStatus.SERVICE_UNAVAILABLE, describe_failure(error))
                return
            self._send_json(HTTPStatus.OK, state if state is not None else {"busy": True})

        def _get_effect_file(self, tree_id, effect_id, resource):
            link = self._connected_link(tree_id)
            if link is None:
                return
            if resource == "/reference":
                path = link.store.reference_path(effect_id) if link.store and link.store.entry(effect_id) else None
                if path is None:
                    self._send_error(HTTPStatus.NOT_FOUND, "картинки нет")
                else:
                    self._send_file(path, REFERENCE_CONTENT_TYPES[path.rsplit(".", 1)[1]], MOVIE_CACHE_SECONDS)
                return
            effect = link.find_effect(effect_id)
            if effect is None:
                self._send_error(HTTPStatus.NOT_FOUND, "нет такого эффекта")
                return
            self._send_file(effect.path, "application/octet-stream", MOVIE_CACHE_SECONDS)

        def _connected_link(self, tree_id):
            link = links.get(tree_id)
            if link is None:
                self._send_error(HTTPStatus.NOT_FOUND, "нет такой ёлки")
            elif link.tree.host is None:
                self._send_error(HTTPStatus.CONFLICT, "эта ёлка пока не подключена")
            else:
                return link
            return None

        def _discard_body(self):
            """Unread request bytes make the socket close with a reset, and the client loses the response."""
            length = min(int(self.headers.get("Content-Length") or 0), MAX_BODY_BYTES)
            if length > 0:
                self.rfile.read(length)

        def _read_json_body(self, limit=MAX_BODY_BYTES):
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > limit:
                self._send_error(HTTPStatus.BAD_REQUEST, "запрос пустой или слишком большой")
                return None
            try:
                body = json.loads(self.rfile.read(length))
            except ValueError:
                self._send_error(HTTPStatus.BAD_REQUEST, "битый JSON")
                return None
            if not isinstance(body, dict):
                self._send_error(HTTPStatus.BAD_REQUEST, "нужен JSON-объект")
                return None
            return body

        def _send_json(self, status, data):
            self._send_bytes(status, json.dumps({"ok": True, "data": data, "error": None}).encode(),
                             "application/json; charset=utf-8", cache_seconds=0)

        def _send_error(self, status, message):
            self._send_bytes(status, json.dumps({"ok": False, "data": None, "error": message}).encode(),
                             "application/json; charset=utf-8", cache_seconds=0)

        def _send_file(self, path, content_type, cache_seconds):
            try:
                with open(path, "rb") as served_file:
                    payload = served_file.read()
            except OSError as error:
                self.log_message("cannot read %s: %r", path, error)
                self._send_error(HTTPStatus.INTERNAL_SERVER_ERROR, "файл не читается")
                return
            self._send_bytes(HTTPStatus.OK, payload, content_type, cache_seconds)

        def _send_bytes(self, status, payload, content_type, cache_seconds):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", f"max-age={cache_seconds}" if cache_seconds else "no-store")
            self.end_headers()
            self.wfile.write(payload)

        def log_request(self, code="-", size="-"):
            if not str(getattr(code, "value", code)).startswith("2"):
                super().log_request(code, size)

    return PanelHandler


def main():
    parser = argparse.ArgumentParser(description="Web panel for Twinkly trees")
    parser.add_argument("--config", required=True, help="trees.json, see examples/trees.example.json")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--bind", default="0.0.0.0", help="address to listen on")
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        trees = load_trees(args.config)
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"bad config {args.config}: {error!r}")
    links = {tree.tree_id: TreeLink(tree, GeneratedStore(generated_folder(args.config, tree.tree_id), tree.led_count)
                                    if tree.host else None)
             for tree in trees}
    chat_service = None
    if "llm" in config:
        from treelab.panel.llm.llm_gateway import GatewayError
        from treelab.panel.llm.service import ChatService
        try:
            chat_service = ChatService(config["llm"], os.path.join(os.path.dirname(os.path.abspath(args.config)), "drafts"))
        except GatewayError as error:
            sys.exit(f"llm section: {error}")
    server = ThreadingHTTPServer((args.bind, args.port), make_handler(links, chat_service))
    print(f"twinkly panel on {args.bind}:{args.port}, trees: {', '.join(links)}, "
          f"effect chat: {'on' if chat_service else 'off'}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
