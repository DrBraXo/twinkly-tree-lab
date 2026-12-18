"""python3 -m unittest discover tests   (from the repository root)"""
import json
import os
import unittest

from treelab.engine.effect_spec import MAX_SECONDS, MIN_SECONDS, SpecError, normalize, total_seconds
from treelab.engine.scene_renderer import FPS, Movie, render
from treelab.tree_kit import load_layout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAYOUT_PATH = os.path.join(ROOT, "examples", "sample_layout.json")
LAYOUT = load_layout(LAYOUT_PATH)

EVERY_FEATURE = {
    "title": "Проверка всего",
    "movie_name": "Все слои!",
    "palette": [
        {"name": "night", "hex": "#101830", "kind": "muted", "brightness": 0.4},
        {"name": "ember", "hex": "#ff6a00", "kind": "glow", "brightness": 1},
        {"name": "ice", "hex": "#e8f4ff", "kind": "white", "brightness": 0.8},
        {"name": "magenta", "hex": "#ff2bd6", "kind": "glow"},
    ],
    "scenes": [
        {"name": "hunters", "seconds": 8,
         "background": {"type": "gradient", "stops": [[0, "night"], [1, "magenta"]], "texture": 0.6},
         "layers": [{"type": "walkers", "color": "ember", "count": 2, "trail": 0.5, "jumps": 1, "ripple_color": "magenta",
                     "pulse": 0.5},
                    {"type": "sparkles", "colors": ["ice", "magenta"], "density": 0.6}]},
        {"name": "fire", "seconds": 8, "background": {"type": "flow", "colors": ["night", "ember", "magenta"]},
         "layers": [{"type": "particles", "color": "ember", "direction": "up"},
                    {"type": "bursts", "colors": ["ice"], "rate": 0.8}]},
        {"name": "spin", "seconds": 8, "background": {"type": "spin", "colors": ["ember", "magenta"], "direction": "ccw"},
         "layers": [{"type": "rings", "color": "ice", "motion": "tilt", "count": 2},
                    {"type": "beam", "color": "ice", "count": 2}]},
        {"name": "city", "seconds": 8, "background": {"type": "gradient", "stops": [[0.5, "night"]]},
         "layers": [{"type": "towers", "colors": ["magenta", "ember"], "count": 6},
                    {"type": "wave", "color": "ice", "direction": "down"},
                    {"type": "rings", "color": "magenta", "motion": "rise", "count": 2}]},
    ],
}


class SpecTests(unittest.TestCase):
    def test_accepts_every_feature_and_keeps_scene_order(self):
        spec = normalize(EVERY_FEATURE)
        self.assertEqual([scene["name"] for scene in spec["scenes"]], ["hunters", "fire", "spin", "city"])
        self.assertEqual(total_seconds(spec), 32)

    def test_movie_name_is_short_ascii(self):
        spec = normalize(dict(EVERY_FEATURE, movie_name="Гран-при Grand Prix Final 2026"))
        self.assertLessEqual(len(spec["movie_name"]), 14)
        self.assertTrue(spec["movie_name"].isascii())

    def test_clamps_shares_and_counts(self):
        raw = json.loads(json.dumps(EVERY_FEATURE))
        raw["scenes"][0]["layers"][0].update(speed=7, size=-3, count=99, jumps="many")
        walker = normalize(raw)["scenes"][0]["layers"][0]
        self.assertEqual((walker["speed"], walker["size"], walker["count"], walker["jumps"]), (1.0, 0.0, 8, 0))

    def test_reports_unknown_color_and_layer_type(self):
        raw = json.loads(json.dumps(EVERY_FEATURE))
        raw["scenes"][0]["layers"][0]["color"] = "gold"
        raw["scenes"][1]["layers"].append({"type": "helix"})
        with self.assertRaises(SpecError) as raised:
            normalize(raw)
        text = str(raised.exception)
        self.assertIn("'gold'", text)
        self.assertIn("'helix'", text)

    def test_allows_white_backgrounds_for_snow(self):
        raw = json.loads(json.dumps(EVERY_FEATURE))
        raw["scenes"][1]["background"]["colors"] = ["night", "ice"]
        self.assertEqual(normalize(raw)["scenes"][1]["background"]["colors"], ["night", "ice"])

    def test_brightness_zero_is_an_unlit_led(self):
        from treelab.engine.scene_renderer import led_palette
        colors = led_palette({"off": {"hex": "#ff6a00", "kind": "glow", "brightness": 0.0},
                              "dim": {"hex": "#ff6a00", "kind": "glow", "brightness": 0.1},
                              "snow": {"hex": "#ffffff", "kind": "white", "brightness": 1.0}})
        self.assertEqual(tuple(colors["off"]), (0, 0, 0))
        self.assertGreater(max(colors["dim"]), 0)
        self.assertEqual(tuple(colors["snow"]), (255, 255, 255))

    def test_rejects_bad_hex_and_missing_scenes(self):
        with self.assertRaises(SpecError) as raised:
            normalize({"palette": [{"name": "a", "hex": "red"}], "scenes": []})
        self.assertTrue(any("hex" in error for error in raised.exception.errors))
        self.assertTrue(any("scene" in error for error in raised.exception.errors))

    def test_stretches_short_and_trims_long_loops(self):
        short = json.loads(json.dumps(EVERY_FEATURE))
        for scene in short["scenes"]:
            scene["seconds"] = 6
        self.assertGreaterEqual(total_seconds(normalize(short)), MIN_SECONDS)
        long = json.loads(json.dumps(EVERY_FEATURE))
        long["scenes"] = long["scenes"] * 2
        for scene in long["scenes"]:
            scene["seconds"] = 30
        self.assertLessEqual(total_seconds(normalize(long)), MAX_SECONDS)


class RendererTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = normalize(EVERY_FEATURE)
        cls.frames = render(cls.spec, LAYOUT)

    def test_frame_count_and_size(self):
        self.assertEqual(len(self.frames), total_seconds(self.spec) * FPS)
        self.assertTrue(all(len(frame) == len(LAYOUT) * 3 for frame in self.frames))

    def test_is_deterministic(self):
        movie = Movie(self.spec, LAYOUT)
        self.assertEqual(movie.frame(37), self.frames[37])

    def test_loop_seam_is_smooth(self):
        def delta(first, second):
            return sum(abs(a - b) for a, b in zip(first, second)) / len(first)
        steps = [delta(self.frames[index], self.frames[index + 1]) for index in range(len(self.frames) - 1)]
        median = sorted(steps)[len(steps) // 2]
        seam = delta(self.frames[-1], self.frames[0])
        self.assertLess(seam, 4 * max(median, 1.0))

    def test_no_whole_tree_flash(self):
        def mean(frame):
            return sum(frame) / len(frame)
        brightness = [mean(frame) for frame in self.frames]
        jumps = [abs(a - b) for a, b in zip(brightness, brightness[1:] + brightness[:1])]
        self.assertLess(max(jumps), 12)


if __name__ == "__main__":
    unittest.main()


class FakeGateway:
    """Canned model answers by purpose; records what was asked."""

    def __init__(self, chat_turns):
        self.chat_turns = list(chat_turns)
        self.calls = []

    def ensure_budget(self, reserve_rub):
        pass

    def respond(self, model, instructions, user_input, purpose, **options):
        from treelab.panel.llm.llm_gateway import Reply
        self.calls.append((purpose, user_input))
        self.images = getattr(self, "images", []) + [(purpose, options.get("image"))]
        if purpose in ("tree chat", "tree edit"):
            text = json.dumps(self.chat_turns.pop(0), ensure_ascii=False)
        elif purpose == "tree research":
            text = json.dumps({"topic": "test", "summary": "тестовая тема", "palette": []}, ensure_ascii=False)
        else:
            text = json.dumps(EVERY_FEATURE, ensure_ascii=False)
        return Reply(text, 1.5, 0.1, 1 if purpose == "tree research" else 0, [{"title": "src", "url": "https://x"}])


class ChatTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from treelab.panel.llm.effect_chat import ChatDesk
        from treelab.panel.generated_store import GeneratedStore
        from treelab.panel.tree_service import Tree
        self.work = tempfile.TemporaryDirectory()
        tree = Tree("test", "Тест", "192.0.2.1", "", LAYOUT_PATH, len(LAYOUT), ())

        class Link:
            pass
        self.link = Link()
        self.link.tree = tree
        self.link.store = GeneratedStore(os.path.join(self.work.name, "generated"), tree.led_count)
        self.make_desk = lambda gateway: ChatDesk(gateway, os.path.join(self.work.name, "drafts"))
        self.ChatDesk = ChatDesk

    def tearDown(self):
        self.work.cleanup()

    def wait(self, desk, chat_id):
        import time
        for _ in range(600):
            snapshot = desk.snapshot(chat_id)
            if snapshot["status"] == "idle":
                return snapshot
            time.sleep(0.1)
        self.fail("chat turn did not finish")

    def test_question_then_generate_then_refine_then_save(self):
        gateway = FakeGateway([
            {"reply": "Что важнее: болото или охотники?", "action": "ask", "brief": ""},
            {"reply": "Делаю", "action": "generate", "brief": "Hunt: охотники в Dark Sight"},
            {"reply": "Увеличу охотников", "action": "refine", "brief": "охотники крупнее"},
        ])
        desk = self.make_desk(gateway)
        chat_id = desk.create(self.link)["id"]
        desk.send(chat_id, "вайб Hunt: Showdown")
        asked = self.wait(desk, chat_id)
        self.assertEqual(asked["messages"][-1]["kind"], "question")
        self.assertIsNone(asked["draft"])

        desk.send(chat_id, "охотники важнее")
        drafted = self.wait(desk, chat_id)
        self.assertEqual(drafted["messages"][-1]["kind"], "draft")
        self.assertEqual(drafted["draft"]["version"], 1)
        self.assertIsNotNone(desk.draft_effect(chat_id))

        desk.send(chat_id, "сделай охотников крупнее")
        refined = self.wait(desk, chat_id)
        self.assertEqual(refined["draft"]["version"], 2)
        research_calls = [purpose for purpose, _ in gateway.calls if purpose == "tree research"]
        self.assertEqual(len(research_calls), 1, "an edit must reuse the research, not search again")
        design_inputs = [text for purpose, text in gateway.calls if purpose == "tree design"]
        self.assertIn("охотники крупнее", design_inputs[-1])

        saved = desk.save(chat_id)
        entries = self.link.store.entries()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0][1]["id"], saved["saved_id"])
        self.assertGreater(entries[0][1]["cost_rub"], 0)

    def test_generate_now_skips_questions(self):
        gateway = FakeGateway([])
        desk = self.make_desk(gateway)
        chat_id = desk.create(self.link)["id"]
        desk.send(chat_id, "огонь", generate_now=True)
        snapshot = self.wait(desk, chat_id)
        self.assertEqual(snapshot["draft"]["version"], 1)
        self.assertNotIn("tree chat", [purpose for purpose, _ in gateway.calls])

    def test_rejects_empty_generate_and_parallel_turns(self):
        from treelab.panel.llm.effect_chat import ChatBusy
        from treelab.panel.llm.effect_generation import GenerationError
        gateway = FakeGateway([{"reply": "Делаю", "action": "generate", "brief": "огонь"}])
        desk = self.make_desk(gateway)
        chat_id = desk.create(self.link)["id"]
        with self.assertRaises(GenerationError):
            desk.send(chat_id, "", generate_now=True)
        with self.assertRaises(GenerationError):
            desk.save(chat_id)
        desk.send(chat_id, "огонь")
        with self.assertRaises(ChatBusy):
            desk.send(chat_id, "ещё")
        self.wait(desk, chat_id)


TINY_PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


class ReferenceTests(unittest.TestCase):
    def test_accepts_png_and_cleans_palette(self):
        from treelab.panel.llm.reference_image import parse_reference
        reference = parse_reference(TINY_PNG, [{"hex": "#AABBCC", "share": 0.5}, {"hex": "red", "share": 1},
                                               {"hex": "#000000", "share": 7}] + [{"hex": "#111111", "share": 0.1}] * 9)
        self.assertEqual(reference["extension"], "png")
        self.assertEqual(reference["palette"][0], {"hex": "#aabbcc", "share": 0.5})
        self.assertEqual(reference["palette"][1]["share"], 1.0)
        self.assertLessEqual(len(reference["palette"]), 8)

    def test_rejects_non_images(self):
        from treelab.panel.llm.effect_generation import GenerationError
        from treelab.panel.llm.reference_image import parse_reference
        for bad in ("data:text/html;base64,PGI+", "data:image/png;base64,!!!", "data:image/jpeg;base64,aGVsbG8=",
                    "http://example.com/a.png"):
            with self.assertRaises(GenerationError, msg=bad):
                parse_reference(bad, [])
        self.assertIsNone(parse_reference(None, []))


class ChatPictureTests(ChatTests):
    def test_picture_reaches_every_call_and_is_saved(self):
        gateway = FakeGateway([{"reply": "Делаю по картинке", "action": "generate", "brief": "закат над морем"}])
        desk = self.make_desk(gateway)
        chat_id = desk.create(self.link)["id"]
        desk.send(chat_id, "", image=TINY_PNG, palette=[{"hex": "#ff8800", "share": 0.6}])
        snapshot = self.wait(desk, chat_id)
        self.assertEqual(snapshot["draft"]["version"], 1)
        self.assertTrue(snapshot["messages"][0]["image"])
        self.assertEqual({purpose for purpose, image in gateway.images if image == TINY_PNG},
                         {"tree chat", "tree research", "tree design"})
        research_text = next(text for purpose, text in gateway.calls if purpose == "tree research")
        self.assertIn("#ff8800 60%", research_text)
        saved = desk.save(chat_id)
        path = self.link.store.reference_path(saved["saved_id"])
        self.assertTrue(path.endswith("reference.png") and os.path.exists(path))


class SiteColorsTests(unittest.TestCase):
    def test_svg_logo_colors_lead_over_page_chrome(self):
        from unittest import mock
        from treelab.panel.llm import site_colors
        html = ('<style>.a{color:#0f3eee}.b{color:#0f3eee}.c{color:#0f3eee}</style>'
                '<img alt="Logo" src="/media/new-logo.svg"><link rel="icon" href="/favicon.svg">')
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><path fill="#7B2FF7"/><path fill="#00B4FF"/></svg>'
        assets = []

        def fetch_bytes(url, limit):
            assets.append(url)
            return svg, url
        with mock.patch.object(site_colors, "_fetch", return_value=(html, "https://www.isu.example/")), \
                mock.patch.object(site_colors, "_fetch_bytes", side_effect=fetch_bytes):
            snapshot = site_colors.site_snapshot("https://www.isu.example/")
        self.assertEqual(assets, ["https://www.isu.example/media/new-logo.svg", "https://www.isu.example/favicon.svg"])
        self.assertEqual({color["hex"] for color in snapshot["palette"][:2]}, {"#7b2ff7", "#00b4ff"})
        self.assertIn("#0f3eee", [color["hex"] for color in snapshot["palette"]])
        self.assertIsNone(snapshot["cover"])

    def test_takes_the_site_cover_as_a_picture(self):
        from unittest import mock
        import base64
        from treelab.panel.llm import site_colors
        png = base64.b64decode(TINY_PNG.split(",", 1)[1])
        html = '<meta property="og:image" content="/hero.png"><meta name="twitter:image" content="/x.png">'
        with mock.patch.object(site_colors, "_fetch", return_value=(html, "https://game.example/")), \
                mock.patch.object(site_colors, "_fetch_bytes", return_value=(png, "https://game.example/hero.png")) as fetch:
            snapshot = site_colors.site_snapshot("https://game.example/")
        self.assertEqual(snapshot["cover"], TINY_PNG)
        self.assertEqual(fetch.call_args_list[0][0][0], "https://game.example/hero.png")

    def test_refuses_lan_and_non_web_addresses(self):
        from treelab.panel.llm.site_colors import SiteError, _check_public
        for url in ("http://192.168.0.1/", "http://127.0.0.1:8090/api", "http://localhost/", "file:///etc/passwd",
                    "ftp://example.com/", "http://10.0.0.5/", "http://[::1]/"):
            with self.assertRaises(SiteError, msg=url):
                _check_public(url)

    def test_counts_brand_colors_and_drops_page_chrome(self):
        from unittest import mock
        from treelab.panel.llm import site_colors
        html = ("<style>.a{color:#6E73EE}.b{color:#6e73ef}.j{border-color:#6d72ed}.c{background:rgb(255,164,230)}.d{color:#fff}"
                ".e{color:#171a24}.f{color:#888888}.g{color:#ffdf39}.h{color:#ffdf39}.i{fill:#f0f}</style>")
        with mock.patch.object(site_colors, "_fetch", return_value=(html, "https://crowd.example/")):
            palette = site_colors.site_snapshot("https://crowd.example/")["palette"]
        hexes = [color["hex"] for color in palette]
        self.assertEqual(hexes[0], "#6e73ee", "near-identical violets merge and lead")
        self.assertIn("#ffa4e6", hexes)
        self.assertIn("#ffdf39", hexes)
        self.assertNotIn("#ffffff", hexes)
        self.assertNotIn("#888888", hexes)
        self.assertNotIn("#171a24", hexes)
        self.assertAlmostEqual(sum(color["share"] for color in palette), 1.0, places=2)


class BrandColorTests(unittest.TestCase):
    def test_site_colors_go_to_design_and_override_guesses(self):
        from unittest import mock
        from treelab.panel.llm import effect_designer
        notes = {"topic": "Crowd", "official_site": "https://crowd.example/", "has_brand_colors": True,
                 "palette": [{"name": "red", "hex": "#fc3f1d", "source": "not found"}]}
        with mock.patch.object(effect_designer, "site_snapshot",
                               return_value={"palette": [{"hex": "#6e73ee", "share": 0.6}], "cover": TINY_PNG}):
            enriched = effect_designer.with_site_colors(notes)
        gateway = FakeGateway([])
        effect_designer.design(gateway, "Yandex Crowd", enriched)
        request = next(text for purpose, text in gateway.calls if purpose == "tree design")
        self.assertIn("#6e73ee 60%", request)
        self.assertIn("ignore guessed colors", request)
        self.assertIn("official site's cover", request)
        self.assertNotIn("base64", request, "the cover goes as an image, not inside the text")
        self.assertEqual([image for purpose, image in gateway.images if purpose == "tree design"], [TINY_PNG])
        self.assertFalse(effect_designer.colors_unsourced(enriched, None))

    def test_failed_site_fetch_is_a_note_and_marks_colors_unsourced(self):
        from unittest import mock
        from treelab.panel.llm import effect_designer
        from treelab.panel.llm.site_colors import SiteError
        notes = {"official_site": "http://192.168.0.1/", "has_brand_colors": True}
        with mock.patch.object(effect_designer, "site_snapshot", side_effect=SiteError("private")):
            enriched = effect_designer.with_site_colors(notes)
        self.assertEqual(enriched["site_colors"], [])
        self.assertTrue(effect_designer.colors_unsourced(enriched, None))
        self.assertFalse(effect_designer.colors_unsourced(enriched, {"image": "x"}))
        self.assertFalse(effect_designer.colors_unsourced({"has_brand_colors": False}, None))
        self.assertTrue(effect_designer.colors_unsourced({"has_brand_colors": False, "official_site": "https://x"}, None))


class ChatBrandWarningTests(ChatTests):
    def test_draft_warns_when_brand_colors_are_a_guess(self):
        gateway = FakeGateway([])
        research_notes = {"topic": "Crowd", "summary": "", "palette": [], "official_site": "", "has_brand_colors": True}
        original = gateway.respond

        def respond(model, instructions, user_input, purpose, **options):
            reply = original(model, instructions, user_input, purpose, **options)
            if purpose == "tree research":
                return reply.__class__(json.dumps(research_notes), reply.cost_rub, reply.seconds, 1, [])
            return reply
        gateway.respond = respond
        desk = self.make_desk(gateway)
        chat_id = desk.create(self.link)["id"]
        desk.send(chat_id, "Yandex Crowd", generate_now=True)
        snapshot = self.wait(desk, chat_id)
        self.assertIn("Пришли логотип или скрин", snapshot["messages"][-1]["text"])


class GameScreensTests(unittest.TestCase):
    @staticmethod
    def jpeg(color):
        import io
        from PIL import Image
        buffer = io.BytesIO()
        Image.new("RGB", (60, 34), color).save(buffer, "JPEG", quality=95)
        return buffer.getvalue()

    def test_palette_shares_follow_area_greys_included(self):
        from treelab.panel.llm.game_screens import screens_palette
        palette = screens_palette([self.jpeg((90, 90, 85)), self.jpeg((90, 90, 85)), self.jpeg((230, 120, 20))])
        self.assertAlmostEqual(palette[0]["share"], 2 / 3, places=2)
        self.assertAlmostEqual(palette[1]["share"], 1 / 3, places=2)
        grey = tuple(int(palette[0]["hex"][index:index + 2], 16) for index in (1, 3, 5))
        self.assertTrue(all(abs(a - b) <= 6 for a, b in zip(grey, (90, 90, 85))))

    def test_contact_sheet_is_one_jpeg(self):
        from treelab.panel.llm.game_screens import contact_sheet
        sheet = contact_sheet([self.jpeg((10, 20, 30))] * 4)
        self.assertTrue(sheet.startswith("data:image/jpeg;base64,"))

    def test_screens_go_to_design_and_beat_site_colors(self):
        from unittest import mock
        from treelab.panel.llm import effect_designer
        from treelab.panel.llm import game_screens
        notes = {"is_video_game": True, "game_title": "Hunt: Showdown 1896", "has_brand_colors": True,
                 "site_colors": [{"hex": "#d7263d", "share": 1.0}]}
        screens = {"app_id": 594650, "name": "Hunt: Showdown 1896", "images": [self.jpeg((90, 90, 85))] * 2}
        with mock.patch.object(game_screens, "steam_screens", return_value=screens):
            enriched = effect_designer.with_game_screens(notes)
        self.assertEqual(enriched["screens_count"], 2)
        self.assertTrue(enriched[effect_designer.SITE_COVER_KEY].startswith("data:image/jpeg"))
        gateway = FakeGateway([])
        effect_designer.design(gateway, "вайб Hunt", enriched)
        request = next(text for purpose, text in gateway.calls if purpose == "tree design")
        self.assertIn("gameplay screenshots of Hunt: Showdown 1896", request)
        self.assertLess(request.index("gameplay screenshots"), request.index("official site"))
        self.assertIn("sheet of the game's screenshots", request)

    def test_steam_failure_is_only_a_note(self):
        from unittest import mock
        from treelab.panel.llm import effect_designer
        from treelab.panel.llm import game_screens
        with mock.patch.object(game_screens, "steam_screens", side_effect=game_screens.ScreensError("нет")):
            enriched = effect_designer.with_game_screens({"is_video_game": True, "game_title": "X"})
        self.assertEqual(enriched["screens_error"], "нет")
        self.assertNotIn(effect_designer.SITE_COVER_KEY, enriched)


class FrameEditTests(unittest.TestCase):
    @staticmethod
    def solid(color, count=len(LAYOUT)):
        return bytes(color) * count

    def test_speed_keeps_the_loop_and_blends(self):
        from treelab.engine.frame_edits import resample
        frames = [self.solid((index * 10, 0, 0)) for index in range(20)]
        faster = resample(frames, 2.0)
        self.assertEqual(len(faster), 10)
        slower = resample(frames, 0.5)
        self.assertEqual(len(slower), 40)
        self.assertEqual(slower[1][0], 5, "a slow-down blends neighbours, no repeated frames")
        self.assertEqual(slower[-1][0], round(190 * 0.5), "the last frame blends into the first across the seam")

    def test_recolor_changes_hue_and_keeps_each_led_brightness(self):
        from treelab.engine.frame_edits import measure_palette, normalize_edits, recolor
        frame = self.solid((200, 0, 0), 200) + self.solid((50, 0, 0), 100) + self.solid((0, 0, 0), 100)
        palette = measure_palette([frame])
        self.assertEqual(len(palette), 1)
        edits = normalize_edits({"recolor": [{"from": palette[0]["hex"], "to": "#0000ff"}]}, palette)
        out = recolor([frame], edits["recolor"])[0]
        self.assertEqual(tuple(out[0:3]), (0, 0, 200))
        self.assertEqual(tuple(out[200 * 3:200 * 3 + 3]), (0, 0, 50))
        self.assertEqual(tuple(out[-3:]), (0, 0, 0))

    def test_whole_spin_turn_closes_the_loop(self):
        from treelab.engine.frame_edits import spin
        frame = bytes(value for index in range(len(LAYOUT)) for value in (index % 256, 0, 0))
        spun = spin([frame] * 30, 1, LAYOUT)
        self.assertEqual(spun[0], frame, "frame 0 is not turned")
        self.assertNotEqual(spun[15], frame, "half a turn moves the picture")

    def test_normalize_clamps_and_refuses_empty_plans(self):
        from treelab.engine.frame_edits import EditError, normalize_edits
        edits = normalize_edits({"speed": 99, "brightness": 0, "spin_turns": 9, "reverse": 1}, [])
        self.assertEqual((edits["speed"], edits["brightness"], edits["spin_turns"], edits["reverse"]), (4.0, 0.3, 4, True))
        with self.assertRaises(EditError):
            normalize_edits({"speed": 1, "recolor": [{"from": "#123456", "to": "#ffffff"}]}, [])

    def test_slowing_past_tree_memory_is_refused(self):
        from treelab.engine.frame_edits import EditError, apply_edits, normalize_edits
        frames = [self.solid((10, 10, 10))] * 1000
        with self.assertRaises(EditError):
            apply_edits(frames, normalize_edits({"speed": 0.25}, []), LAYOUT)


class NewVersionTests(ChatTests):
    def setUp(self):
        super().setUp()
        from treelab.panel.tree_service import Effect
        red = bytes((200, 0, 0)) * len(LAYOUT)
        self.movie = os.path.join(self.work.name, "crowd.bin")
        with open(self.movie, "wb") as movie_file:
            movie_file.write(red * 30)
        library = Effect("crowd", "Yandex Crowd 2", "Yandex Crowd", "волна", self.movie, 30)
        self.link.tree = self.link.tree.__class__(self.link.tree.tree_id, self.link.tree.title, self.link.tree.host, "",
                                                  self.link.tree.layout_path, self.link.tree.led_count, (library,))

        def find_effect(effect_id):
            found = self.link.tree.effect(effect_id)
            entry = None if found else self.link.store.entry(effect_id)
            return found or (entry[0] if entry else None)
        self.link.find_effect = find_effect

    def test_recolor_then_faster_saves_v2_and_keeps_the_original(self):
        from treelab.engine.frame_edits import measure_palette, split_frames
        palette_hex = measure_palette(split_frames(open(self.movie, "rb").read(), len(LAYOUT)))[0]["hex"]
        gateway = FakeGateway([
            {"reply": "Перекрашу в синий", "action": "edit", "edits": {"recolor": [{"from": palette_hex, "to": "#0000ff"}]}},
            {"reply": "Ускорю", "action": "edit", "edits": {"speed": 2}},
        ])
        desk = self.make_desk(gateway)
        original = open(self.movie, "rb").read()
        chat_id = desk.create(self.link, "crowd")["id"]
        desk.send(chat_id, "сделай в других цветах")
        first = self.wait(desk, chat_id)
        self.assertEqual(first["draft"]["version"], 1)
        draft = open(desk.draft_effect(chat_id).path, "rb").read()
        self.assertEqual(tuple(draft[:3]), (0, 0, 200), "recolored, brightness kept")
        desk.send(chat_id, "и быстрее")
        second = self.wait(desk, chat_id)
        self.assertEqual(second["draft"]["seconds"], 1, "30 frames at speed 2 = 15 frames = 1 s")
        self.assertEqual(tuple(open(desk.draft_effect(chat_id).path, "rb").read()[:3]), (0, 0, 200), "edits pile up")
        saved = desk.save(chat_id)
        effect, meta = self.link.store.entry(saved["saved_id"])
        self.assertEqual((meta["base"], meta["version"]), ("crowd", 2))
        self.assertEqual(effect.title, "Yandex Crowd · v2")
        self.assertIsNone(effect.spec_path, "frame edits do not pretend to have a scene spec")
        self.assertEqual(open(self.movie, "rb").read(), original, "the original stays as it was")

    def test_version_of_a_version_is_numbered_under_the_original(self):
        gateway = FakeGateway([{"reply": "Ярче", "action": "edit", "edits": {"brightness": 1.2}}] * 2)
        desk = self.make_desk(gateway)
        first_chat = desk.create(self.link, "crowd")["id"]
        desk.send(first_chat, "ярче")
        self.wait(desk, first_chat)
        v2 = desk.save(first_chat)["saved_id"]
        second_chat = desk.create(self.link, v2)["id"]
        desk.send(second_chat, "ещё ярче")
        self.wait(desk, second_chat)
        v3 = desk.save(second_chat)["saved_id"]
        self.assertEqual(self.link.store.entry(v3)[1]["base"], "crowd")
        self.assertEqual(self.link.store.entry(v3)[1]["version"], 3)

    def test_unknown_base_is_refused(self):
        desk = self.make_desk(FakeGateway([]))
        with self.assertRaises(KeyError):
            desk.create(self.link, "nope")


class LoneSceneSeamTests(unittest.TestCase):
    def test_one_scene_loop_has_no_jump_anywhere(self):
        spec = normalize({"title": "Сферы", "movie_name": "x", "palette": [
            {"name": "red", "hex": "#ff0000"}, {"name": "dark", "hex": "#000000", "brightness": 0}],
            "scenes": [{"name": "s", "seconds": 32, "background": {"type": "gradient", "stops": [[0, "dark"]]},
                        "layers": [{"type": "spheres", "colors": ["red"], "count": 2, "speed": 0.5},
                                   {"type": "walkers", "color": "red", "speed": 0.8}]}]})
        frames = render(spec, LAYOUT)

        def delta(first, second):
            return sum(abs(a - b) for a, b in zip(first, second)) / len(first)
        steps = [delta(frames[index], frames[(index + 1) % len(frames)]) for index in range(len(frames))]
        median = sorted(steps)[len(steps) // 2]
        self.assertLess(max(steps), 4 * max(median, 1.0), f"worst step {max(steps):.1f} vs median {median:.1f}")

    def test_new_primitives_render(self):
        spec = normalize({"title": "x", "movie_name": "x", "palette": [
            {"name": "a", "hex": "#ff0080"}, {"name": "b", "hex": "#2000a0"}, {"name": "c", "hex": "#00ffa0"}],
            "scenes": [{"name": "p", "seconds": 12, "background": {"type": "plasma", "colors": ["a", "b", "c"]},
                        "layers": [{"type": "lightning", "color": "c", "rate": 1}]},
                       {"name": "s", "seconds": 12, "background": {"type": "solid", "shape": "octahedron", "colors": ["a", "b"]},
                        "layers": [{"type": "contagion", "color": "c", "recovered_color": "b", "count": 2}]},
                       {"name": "o", "seconds": 12, "background": {"type": "gradient", "stops": [[0, "b"]]},
                        "layers": [{"type": "spheres", "colors": ["a", "c"], "count": 2}]}]})
        frames = render(spec, LAYOUT)
        self.assertEqual(len(frames), 36 * FPS)
        self.assertGreater(len(set(frames)), 100)


class CloseLoopTests(unittest.TestCase):
    def test_crossfade_removes_the_jump_back_to_start(self):
        from treelab.engine.frame_edits import close_loop
        frames = [bytes((index * 2, 0, 0)) * 4 for index in range(100)]
        looped = close_loop(frames, seconds=1.0)
        self.assertEqual(len(looped), 100 - 15)
        steps = [abs(looped[(index + 1) % len(looped)][0] - looped[index][0]) for index in range(len(looped))]
        self.assertLessEqual(max(steps), 12, "no step bigger than the crossfade's own")


class SpinLoopTests(unittest.TestCase):
    def test_spin_background_closes_the_loop(self):
        spec = normalize({"title": "x", "movie_name": "x", "palette": [{"name": "r", "hex": "#ff0000"}, {"name": "b", "hex": "#0000ff"}],
                          "scenes": [{"name": "s", "seconds": 32, "background": {"type": "spin", "colors": ["r", "b"], "speed": 0.7}, "layers": []}]})
        frames = render(spec, LAYOUT)

        def delta(first, second):
            return sum(abs(a - b) for a, b in zip(first, second)) / len(first)
        steps = [delta(frames[index], frames[index + 1]) for index in range(len(frames) - 1)]
        median = sorted(steps)[len(steps) // 2]
        self.assertLess(delta(frames[-1], frames[0]), 2 * median + 1)


class FakeTwinkly:
    """Just enough xled for power switching: a mode, a current movie, a stored movie list."""

    def __init__(self, mode, movie_id=None, movies=(), preset=0):
        self.token = "token"
        self.mode = mode
        self.movie_id = movie_id
        self.movies = list(movies)
        self.preset = preset

    def login(self):
        return self

    def get(self, path):
        if path == "led/mode":
            return {"mode": self.mode, "name": f"movie {self.movie_id}" if self.mode == "movie" else None}
        if path == "movies":
            return {"movies": [{"id": movie_id, "name": f"movie {movie_id}"} for movie_id in self.movies],
                    "available_frames": 1000}
        if path == "movies/current":
            return {"id": self.movie_id} if self.movie_id is not None else {}
        if path == "led/effects/current":
            return {"preset_id": self.preset}
        raise AssertionError(path)

    def playing(self):
        return self.mode, self.movie_id if self.mode == "movie" else None

    def set_mode(self, mode):
        self.mode = mode

    def play_movie(self, movie_id):
        self.movie_id = movie_id
        self.mode = "movie"

    def resume(self, playing):
        mode, movie_id = playing
        if movie_id is not None:
            self.play_movie(movie_id)
        else:
            self.set_mode(mode)


class PowerTests(unittest.TestCase):
    def link_with(self, device):
        from treelab.panel.tree_service import Tree, TreeLink
        tree = Tree("test", "Тест", "192.0.2.1", "", None, len(LAYOUT), ())
        link = TreeLink(tree)
        link._client = device
        return link

    def test_off_then_on_brings_back_the_native_effect_even_with_movies_stored(self):
        device = FakeTwinkly("effect", movies=[7], preset=3)
        link = self.link_with(device)

        off = link.set_power(False)
        on = link.set_power(True)

        self.assertEqual("off", off["mode"])
        self.assertEqual("effect", on["mode"])
        self.assertEqual(3, on["effect"])

    def test_off_then_on_brings_back_the_movie_that_played(self):
        device = FakeTwinkly("movie", movie_id=5, movies=[4, 5])
        link = self.link_with(device)

        link.set_power(False)
        on = link.set_power(True)

        self.assertEqual(("movie", 5), (on["mode"], device.movie_id))

    def test_on_after_panel_restart_plays_a_stored_movie(self):
        device = FakeTwinkly("off", movies=[9])
        link = self.link_with(device)

        on = link.set_power(True)

        self.assertEqual(("movie", 9), (on["mode"], device.movie_id))

    def test_on_with_empty_memory_falls_back_to_built_in_effects(self):
        link = self.link_with(FakeTwinkly("off"))

        self.assertEqual("effect", link.set_power(True)["mode"])

    def test_on_leaves_a_lit_tree_alone(self):
        device = FakeTwinkly("movie", movie_id=2, movies=[1, 2])
        link = self.link_with(device)

        link.set_power(True)

        self.assertEqual(2, device.movie_id)

    def test_realtime_mode_is_not_remembered_because_it_holds_no_picture(self):
        device = FakeTwinkly("rt", movies=[6])
        link = self.link_with(device)

        link.set_power(False)
        on = link.set_power(True)

        self.assertEqual(("movie", 6), (on["mode"], device.movie_id))

    def test_power_waits_out_a_running_install(self):
        link = self.link_with(FakeTwinkly("movie", movie_id=1, movies=[1]))
        link._job = {"status": "running"}

        self.assertIsNone(link.set_power(False))


class TreePageTests(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "treelab", "panel", "static", "index.html"), encoding="utf-8") as page_file:
            self.template = page_file.read()

    def test_tree_link_pins_the_tree_and_names_the_home_screen_shortcut(self):
        from treelab.panel.pages import page_html

        page = page_html(self.template, "living_room", "Гостиная", "tree2")

        self.assertIn('<meta name="panel-tree" content="living_room">', page)
        self.assertIn("<title>Гостиная</title>", page)
        self.assertIn('<meta name="apple-mobile-web-app-title" content="Гостиная">', page)
        self.assertIn('<link rel="apple-touch-icon" href="/static/icon-tree2.png">', page)
        self.assertIn('<link rel="manifest" href="/manifest/living_room.json">', page)

    def test_root_page_keeps_every_tree(self):
        from treelab.panel.pages import page_html

        page = page_html(self.template)

        self.assertNotIn('<meta name="panel-tree"', page)
        self.assertIn("<title>Ёлки</title>", page)
        self.assertIn('href="/static/icon-all.png"', page)

    def test_tree_title_is_escaped(self):
        from treelab.panel.pages import page_html

        self.assertIn("<title>A&amp;B</title>", page_html(self.template, "test", "A&B"))

    def test_manifest_starts_on_the_tree_page(self):
        from treelab.panel.pages import manifest

        data = manifest("porch", "Крыльцо", "tree3")

        self.assertEqual(("/porch", "Крыльцо", "standalone"), (data["start_url"], data["short_name"], data["display"]))
        self.assertEqual("/static/icon-tree3.png", data["icons"][0]["src"])

    def test_tree_icons_cycle_through_the_fixed_set(self):
        from treelab.panel.pages import TREE_ICONS, tree_icon

        self.assertEqual([TREE_ICONS[0], TREE_ICONS[1], TREE_ICONS[0]], [tree_icon(0), tree_icon(1), tree_icon(len(TREE_ICONS))])


class PanelWithoutLlmTests(unittest.TestCase):
    """The panel as a plain remote: a library rendered for the sample map, a config with no llm section."""

    @classmethod
    def setUpClass(cls):
        import subprocess
        import sys
        import tempfile
        import threading
        from http.server import ThreadingHTTPServer
        from treelab.panel.server import make_handler
        from treelab.panel.tree_service import TreeLink, load_trees

        cls.work = tempfile.TemporaryDirectory()
        library = os.path.join(cls.work.name, "library")
        subprocess.run([sys.executable, "-m", "treelab.tools.render_library", "--layout", LAYOUT_PATH, "--out", library,
                        "--only", "fire"], check=True, capture_output=True, cwd=ROOT)
        config_path = os.path.join(cls.work.name, "trees.json")
        with open(config_path, "w", encoding="utf-8") as config_file:
            json.dump({"trees": [{"id": "test", "title": "Тест", "host": "192.0.2.1", "layout": LAYOUT_PATH,
                                  "galleries": ["library/index.json"]}]}, config_file)
        links = {tree.tree_id: TreeLink(tree) for tree in load_trees(config_path)}
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(links, None))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.work.cleanup()

    def request(self, path, body=None):
        import urllib.error
        import urllib.request
        request = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def test_budget_says_the_chat_is_off(self):
        self.assertEqual((200, {"enabled": False}), (self.request("/api/budget")[0], self.request("/api/budget")[1]["data"]))

    def test_chat_routes_answer_not_found(self):
        status, envelope = self.request("/api/trees/test/chats", {})

        self.assertEqual(404, status)
        self.assertIn("llm", envelope["error"])

    def test_library_rendered_for_the_map_shows_up_with_paths_relative_to_its_index(self):
        status, envelope = self.request("/api/trees")

        effects = {effect["id"]: effect for effect in envelope["data"][0]["effects"]}
        self.assertEqual(200, status)
        self.assertIn("fire", effects)
        self.assertEqual(("Fire", "Библиотека"), (effects["fire"]["movie_name"], effects["fire"]["group"]))

    def test_rendered_movie_is_served_for_the_preview(self):
        import urllib.request
        with urllib.request.urlopen(f"{self.base}/api/trees/test/effects/fire/movie", timeout=10) as response:
            movie = response.read()

        self.assertEqual(0, len(movie) % (len(LAYOUT) * 3))
        self.assertGreater(len(movie), 0)

    def test_panel_core_does_not_load_the_llm_package(self):
        import subprocess
        import sys
        probe = "import sys, treelab.panel.server; print(any(name.startswith('treelab.panel.llm') for name in sys.modules))"

        finished = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, cwd=ROOT, check=True)

        self.assertEqual("False", finished.stdout.strip())
