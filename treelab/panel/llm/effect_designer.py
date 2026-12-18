"""From a wish in words to a tree effect spec: web research of the theme, then a scene design in effect_spec's language.

Two LLM calls (plus one correction if the spec breaks the rules); the renderer does the drawing, so the model
only decides what a human light designer would: story, characters, palette, motion.
"""
import json
import re
import urllib.error

from treelab.panel.llm.site_colors import SiteError, site_snapshot
from treelab.engine.effect_spec import (LAYER_TYPES, MAX_LAYERS, MAX_PALETTE, MAX_SCENES, MAX_SECONDS, MIN_SECONDS, SpecError,
                         normalize)

RESEARCH_MODEL = "deepseek-v4.1-flash"
DESIGN_MODEL = "deepseek-v4.1-flash"
RESEARCH_OUTPUT_TOKENS = 6000
DESIGN_OUTPUT_TOKENS = 12000
MAX_FIX_ROUNDS = 1
EXPECTED_COST_RUB = 15

RESEARCH_INSTRUCTIONS = """You research a theme for a light show on a Christmas tree with 400 LEDs.
Use web search at most 2 times, only for what you do not know well (game art, an event's branding, a team's colors).
Find what a fan of the theme would recognise instantly: who or what the characters are and how they look and move,
signature objects and events, the real color palette with hex codes (from official art, logos, kits, screenshots;
say where each color comes from), the mood, and 3-5 ideas for scenes a light designer could animate.
Colors: only colors you actually saw stated or shown in a source. Never borrow a parent company's or a related
brand's colors for a theme (a Yandex service is not automatically Yandex red); if you did not find the theme's own
colors, write source "not found". Give official_site: the theme's own website (not news or wiki), or "" if none;
has_brand_colors: true if the theme is a brand, team, game, event or product with its own visual identity.
is_video_game: true if the theme is a video game; then game_title = its name as on Steam, in English.
Answer in Russian, as JSON only, matching the schema. Keep it compact: facts over prose."""

RESEARCH_SCHEMA = {
    "type": "object",
    "properties": {
        "topic": {"type": "string"},
        "summary": {"type": "string"},
        "characters": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "look": {"type": "string"}, "motion": {"type": "string"}}}},
        "motifs": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "description": {"type": "string"}, "motion": {"type": "string"}}}},
        "palette": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "hex": {"type": "string"}, "role": {"type": "string"},
            "source": {"type": "string"}}}},
        "mood": {"type": "string"},
        "scene_ideas": {"type": "array", "items": {"type": "string"}},
        "official_site": {"type": "string"},
        "has_brand_colors": {"type": "boolean"},
        "is_video_game": {"type": "boolean"},
        "game_title": {"type": "string"},
    },
    "required": ["topic", "summary", "characters", "motifs", "palette", "mood", "scene_ideas", "official_site",
                 "has_brand_colors"],
}

DESIGN_INSTRUCTIONS = f"""You are a light designer. Turn the research into an animated loop for a real Christmas tree.

THE TREE
- 400 LEDs wound around a cone. Height 0 = bottom, 1 = top; angle = around the trunk. About 11 LED rows from bottom
  to top, so anything thinner than ~2 rows is noise. People see one side, but the back shines through the branches.
- 15 frames per second; the whole loop is {MIN_SECONDS}-{MAX_SECONDS} s and repeats seamlessly; scenes hand over
  with a soft front rising from the bottom (handled for you).
- What reads well: big height bands, figures travelling around the tree, slow sweeps, rising or falling particles,
  rings, growing columns, local blooms. What does not exist here: text, faces, logos, detailed shapes, spirals,
  whole-tree strobes. Tell the story with color, motion and a few strong figures.

LED COLOR RULES
- Any third channel reads as white: pastels wash out. Palette "kind": "glow" = saturated signal colors (fire,
  neon, a glowing figure); "muted" = keeps half the whiteness (game worlds, haze, fog, mud); "white" = ice, snow,
  white lines and stars.
- "brightness" 0..1: dark bases and backgrounds 0.1-0.4, figures and signals 0.8-1. Above ~0.65 steps are barely
  visible: contrast by hue, not by brightness. Dark is a color too: 0 is an unlit LED, 0-0.1 near-off; use darkness
  as negative space, night, silhouettes, pauses between bright moments.
- Never put near-complementary colors next to each other in one gradient or flow (yellow/orange vs blue/violet):
  the middle turns grey-white. Put a dark color between them.
- A small figure on a blue/violet base needs a contrasting color (ice white, magenta, orange): blue on violet vanishes.
- White is welcome where the theme is white: snow, ice, frost, stars, moonlight, a white kit or logo; then it can
  fill a background. Where the theme is colored, big white areas wash its colors out: keep white to accents there.

THE SPEC (JSON). Every number without a unit is a share 0..1 (0 = least, 1 = most); the renderer maps it to safe values.
{{
  "title": "Russian title, up to 48 chars",
  "movie_name": "short Latin name, up to 14 chars",
  "description": "one Russian sentence: what the viewer sees",
  "palette": [{{"name": "ember", "hex": "#ff6a00", "kind": "glow|muted|white", "brightness": 0.9}}],  // 3-{MAX_PALETTE} colors
  "scenes": [  // 3-{MAX_SCENES} scenes, "seconds" 6-30 each, total {MIN_SECONDS}-{MAX_SECONDS}
    {{"name": "...", "seconds": 16,
      "background": one of
        {{"type": "gradient", "stops": [[0.0, "mud"], [0.6, "fog"], [1.0, "sky"]], "texture": 0.4, "texture_speed": 0.3}}
          // colors by height; texture = drifting cloud-like light variation
        {{"type": "flow", "colors": ["dark", "mid", "bright"], "direction": "up|down|around", "speed": 0.5, "scale": 0.5}}
          // a moving noise field, dark->bright by intensity: fire, water, aurora, smoke, crowd
        {{"type": "spin", "colors": ["a", "b", "c"], "speed": 0.4, "tilt": 0.5, "direction": "cw|ccw"}}
          // color bands on a tilted plane turning around the trunk: spins, whirls, carousels
        {{"type": "plasma", "colors": ["a", "b", "c"], "speed": 0.4, "scale": 0.5}}
          // smooth interfering color waves through the whole volume: psychedelic, liquid, magic
        {{"type": "solid", "shape": "tetrahedron|octahedron|cube", "colors": ["inside", "outside"], "speed": 0.4, "size": 0.5}}
          // a big geometric solid slowly turning through the tree, inside one color, outside another
      "layers": [ up to {MAX_LAYERS}, drawn in order over the background:
        {{"type": "walkers", "color": "x", "count": 1-8, "size": 0.5, "height": 0.4, "height_wobble": 0.2,
          "speed": 0.4, "direction": "cw|ccw", "trail": 0.4, "jumps": 0-4, "pulse": 0, "ripple_color": "x or null"}}
          // characters going around the tree: hunters, skaters, players, a ball, a car, a bird.
          // size 0.6-1 for big figures, speed 0 = standing (a beacon, a clue), trail = comet tail,
          // jumps = leaps during the scene, ripple_color = a ring rising from each landing, pulse = breathing glow
        {{"type": "sparkles", "colors": ["x"], "density": 0.5, "lifetime": 0.5}}   // twinkling single LEDs: stars, sequins
        {{"type": "particles", "color": "x", "direction": "up|down", "density": 0.5, "speed": 0.5, "size": 0.4}}
          // embers, sparks, bubbles up; snow, rain, petals down
        {{"type": "rings", "color": "x", "count": 1-8, "motion": "rise|fall|tilt", "speed": 0.4, "width": 0.4}}
          // horizontal rings travelling, or tilted rings slowly precessing (orbits, blade traces, halos)
        {{"type": "beam", "color": "x", "count": 1-8, "speed": 0.3, "width": 0.4, "strength": 0.5, "direction": "cw|ccw"}}
          // vertical spotlight sectors sweeping around
        {{"type": "towers", "colors": ["x"], "count": 1-8, "height": 0.7, "grow": 0.5}}
          // columns growing from the bottom: skyline, equalizer, flames, trees
        {{"type": "wave", "color": "x", "direction": "up|down", "speed": 0.4, "width": 0.4, "strength": 0.7}}
          // a soft band sweeping the whole tree again and again: a stadium wave, a scan
        {{"type": "bursts", "colors": ["x"], "rate": 0.4, "size": 0.5}}
          // local blooms of light at random spots: gunfire, fireworks, magic, camera flashes
        {{"type": "spheres", "colors": ["x", "y", "z"], "count": 1-8, "speed": 0.4, "width": 0.4}}
          // glowing shells growing from points and shrinking back: sonar, ripples in space, energy
        {{"type": "lightning", "color": "x", "rate": 0.3}}
          // jagged bolts down the tree, only the bolt lights: storms, electricity, magic strikes
        {{"type": "contagion", "color": "x", "recovered_color": "y or null", "count": 1-8, "speed": 0.4}}
          // a color spreading from LED to neighbours from seed points, then settling: infection, frost, corruption,
          // fire catching, a crowd joining in
      ]}}
  ]
}}
Layer types are only: {", ".join(LAYER_TYPES)}. Every color must be a palette name.

HOW TO DESIGN
- Each scene shows one recognisable idea of the theme. Characters from the research become walkers with fitting size,
  speed and color; their signature moves become jumps, trails, pulses, ripples, bursts.
- Keep each scene readable: a background plus 1-3 layers is usually best; vary the scenes.
- Use the researched palette; keep its character (a muted game world stays muted, a neon brand stays neon).
- Slow and smooth beats busy. No two strong figures of the same color in one scene unless they are a team.
Answer with the JSON spec only."""

DESIGN_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"}, "movie_name": {"type": "string"}, "description": {"type": "string"},
        "palette": {"type": "array", "items": {"type": "object"}},
        "scenes": {"type": "array", "items": {"type": "object"}},
    },
    "required": ["title", "movie_name", "description", "palette", "scenes"],
}


class DesignError(RuntimeError):
    def __init__(self, message, cost_rub):
        super().__init__(message)
        self.cost_rub = cost_rub


def parse_json(text):
    """The model's JSON, tolerating a ```json fence or chatter around one object."""
    stripped = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", stripped, re.S)
    if fenced:
        stripped = fenced.group(1)
    try:
        return json.loads(stripped)
    except ValueError:
        start, end = stripped.find("{"), stripped.rfind("}")
        if start >= 0 and end > start:
            return json.loads(stripped[start:end + 1])
        raise


def reference_note(reference):
    """Text that goes with an attached picture: its colors measured in the browser over the whole image."""
    if not reference:
        return ""
    colors = ", ".join(f"{color['hex']} {round(color['share'] * 100)}%" for color in reference.get("palette") or [])
    return ("\n\nThe user attached a picture: it is the main reference for the vibe. Describe what is on it (setting, "
            "characters, objects, light, mood) and use it. Colors measured over the whole picture (share of area): "
            f"{colors or 'not measured'}. Take hex codes from these measurements, not by eye; search the web only if "
            "the picture shows something recognisable (a game, an event, a place) whose context helps.")


def research(gateway, wish, reference=None):
    reply = gateway.respond(RESEARCH_MODEL, RESEARCH_INSTRUCTIONS, f"Тема для ёлки: {wish}{reference_note(reference)}",
                            purpose="tree research", tools=[{"type": "web_search"}],
                            json_schema=("research", RESEARCH_SCHEMA), max_output_tokens=RESEARCH_OUTPUT_TOKENS,
                            image=(reference or {}).get("image"))
    try:
        notes = parse_json(reply.text)
    except ValueError:
        notes = {"topic": wish, "summary": reply.text[:3000]}
    return with_game_screens(with_site_colors(notes)), reply


def with_game_screens(notes):
    """For a video game: palette over its Steam screenshots and a sheet of them for the designer; the game's own
    look beats its site and key art. Without Pillow or Steam it only leaves a note."""
    title = str(notes.get("game_title") or "").strip()
    if not notes.get("is_video_game") or not title:
        return notes
    try:
        from treelab.panel.llm.game_screens import ScreensError, contact_sheet, screens_palette, steam_screens
    except ImportError as error:
        return dict(notes, screens_error=f"нет Pillow: {error}")
    try:
        screens = steam_screens(title)
        return dict(notes, screen_colors=screens_palette(screens["images"]), screens_game=screens["name"],
                    screens_count=len(screens["images"]), **{SITE_COVER_KEY: contact_sheet(screens["images"])})
    except (ScreensError, SiteError, urllib.error.URLError, OSError, ValueError) as error:
        return dict(notes, screens_error=str(error)[:200])


def with_site_colors(notes):
    """Adds colors measured on the theme's official site and its cover picture; a failed visit only leaves a note.

    The cover goes under SITE_COVER_KEY: big, shown to the designer, stripped before notes are stored."""
    site = str(notes.get("official_site") or "").strip()
    if not site:
        return notes
    try:
        snapshot = site_snapshot(site)
    except (SiteError, urllib.error.URLError, OSError, ValueError) as error:
        return dict(notes, site_colors=[], site_colors_error=str(error)[:200])
    return dict(notes, site_colors=snapshot["palette"], **({SITE_COVER_KEY: snapshot["cover"]} if snapshot["cover"] else {}))


SITE_COVER_KEY = "site_cover"


def stored_notes(notes):
    return {key: value for key, value in notes.items() if key != SITE_COVER_KEY}


def screens_note(notes):
    colors = notes.get("screen_colors") or []
    if not colors:
        return ""
    measured = ", ".join(f"{color['hex']} {round(color['share'] * 100)}%" for color in colors)
    return (f"\n\nColors measured over {notes.get('screens_count')} gameplay screenshots of {notes.get('screens_game')} "
            f"(share of area, greys included): {measured}. This is how the game really looks: build its world and light "
            "from these (muted greys and browns as 'muted' world colors, the few saturated ones as glowing signals); "
            "site and logo colors only for accents.")


def site_note(notes):
    colors = notes.get("site_colors") or []
    if not colors:
        return ""
    measured = ", ".join(f"{color['hex']} {round(color['share'] * 100)}%" for color in colors)
    return (f"\n\nBrand colors measured on the official site {notes.get('official_site')} (share of use): {measured}. "
            "These are the theme's real colors: build the palette from them (adapting to the LED rules, dropping "
            "pale tints) and ignore guessed colors in the research.")


def colors_unsourced(notes, reference):
    """A branded theme with neither site colors nor a picture: its colors are a guess and the user should know.

    Having an official site counts as branded too: the model sometimes says no while naming the brand's site."""
    branded = bool(notes.get("has_brand_colors")) or bool(str(notes.get("official_site") or "").strip())
    return branded and not notes.get("site_colors") and not notes.get("screen_colors") and not reference


def design(gateway, wish, notes, previous_spec=None, feedback=None, reference=None):
    """(spec, cost) with up to MAX_FIX_ROUNDS corrections fed back from the validator.

    With previous_spec and feedback it edits the current draft instead of starting over."""
    picture = (reference or {}).get("image")
    cover_note = ""
    if not picture and notes.get(SITE_COVER_KEY):
        picture = notes[SITE_COVER_KEY]
        cover_note = ("\n\nThe picture shown is a sheet of the game's screenshots: use it for the world, characters, "
                      "light and mood; take hex codes from the measured screenshot colors." if notes.get("screen_colors")
                      else "\n\nThe picture shown is the official site's cover (og:image): use it for the look, characters "
                      "and mood; take hex codes from the measured site colors.")
    request = (f"Пожелание: {wish}{reference_note(reference)}{screens_note(notes)}{site_note(notes)}{cover_note}\n\n"
               f"Ресёрч темы (JSON):\n{json.dumps(stored_notes(notes), ensure_ascii=False)}\n\n")
    if previous_spec and feedback:
        request += (f"Current spec (JSON):\n{json.dumps(previous_spec, ensure_ascii=False)}\n\n"
                    f"The viewer saw it on the tree and asks: {feedback}\n"
                    "Change what they ask for and keep everything else as it is. Answer with the full JSON spec.")
    else:
        request += "Design the tree effect spec."
    cost = 0.0
    for round_number in range(MAX_FIX_ROUNDS + 1):
        reply = gateway.respond(DESIGN_MODEL, DESIGN_INSTRUCTIONS, request, purpose="tree design",
                                json_schema=("tree_effect", DESIGN_SCHEMA), max_output_tokens=DESIGN_OUTPUT_TOKENS,
                                image=picture)
        cost += reply.cost_rub
        try:
            raw = parse_json(reply.text)
            return normalize(raw), round(cost, 2)
        except (ValueError, SpecError) as error:
            problems = error.errors if isinstance(error, SpecError) else [f"not valid JSON: {error}"]
            if round_number == MAX_FIX_ROUNDS:
                raise DesignError("модель не смогла собрать сцену по правилам: " + "; ".join(problems[:5]), cost) from error
            request = (f"{request}\n\nYour previous answer:\n{reply.text[:12000]}\n\n"
                       f"It breaks the rules: {'; '.join(problems[:12])}\nFix these and answer with the full JSON spec.")
    raise DesignError("модель не ответила", cost)


DIALOG_MODEL = "deepseek-v4.1-flash"
DIALOG_OUTPUT_TOKENS = 3000
DIALOG_ACTIONS = ("ask", "generate", "refine", "answer")

DIALOG_INSTRUCTIONS = """You chat (in Russian) with the owner of a Christmas tree with 400 LEDs on a cone, in a home panel
that generates light effects. Behind you: web research of the theme, a light designer and a renderer. The loop is
32-96 s; it can show color bands, flowing fire/water/aurora, figures travelling around the tree with trails and
jumps, sparkles, rising or falling particles, rings, spotlights, growing columns, waves, local bursts. It cannot
show text, faces, logos or fine shapes.

Decide the next step and answer as JSON {"reply", "action", "brief"}:
- "ask": only if the wish is vague ("что-нибудь красивое") or has clearly different directions and the answer would
  change the effect a lot. Ask at most 3 short questions in one message, with example options. Never ask about
  duration, LEDs, colors of a well-known brand or other things research will find. A known theme alone (a game, an
  event, a team, a film) is enough to start: do not ask, generate. Do not ask twice in a row.
- "generate": enough to start. "brief" = one complete Russian description of what to make, merging everything the
  user said in this chat (theme, mood, wanted characters and moments, what to avoid).
- "refine": a draft exists and the user wants it changed. "brief" = the precise change request in Russian.
- "answer": the user asked something that needs no generation; reply only, "brief" empty.
"reply" = a short friendly Russian message: the questions, or what you are about to do (one sentence)."""

DIALOG_SCHEMA = {
    "type": "object",
    "properties": {"reply": {"type": "string"}, "action": {"type": "string", "enum": list(DIALOG_ACTIONS)},
                   "brief": {"type": "string"}},
    "required": ["reply", "action", "brief"],
}


def converse(gateway, history, has_draft, reference=None):
    """(reply, action, brief, cost) for the next chat turn; history = [(role, text)] oldest first."""
    transcript = "\n".join(f"{'Пользователь' if role == 'user' else 'Ассистент'}: {text}" for role, text in history)
    state = "A draft effect exists and the user has seen it." if has_draft else "No draft yet."
    if reference and has_draft:
        state += (" The user attached a picture (shown): to recolor or restyle the draft by it, choose refine (no new"
                  " research); generate only if they ask for a different effect.")
    elif reference:
        state += (" The user attached a picture (shown): a picture with a wish is enough to generate; put what is on it"
                  " and the wanted vibe into the brief.")
    reply = gateway.respond(DIALOG_MODEL, DIALOG_INSTRUCTIONS, f"{state}\n\nChat so far:\n{transcript}",
                            purpose="tree chat", json_schema=("chat_turn", DIALOG_SCHEMA),
                            max_output_tokens=DIALOG_OUTPUT_TOKENS, image=(reference or {}).get("image"))
    try:
        turn = parse_json(reply.text)
    except ValueError:
        return reply.text.strip()[:600] or "Не понял, переформулируй?", "answer", "", reply.cost_rub
    action = turn.get("action") if turn.get("action") in DIALOG_ACTIONS else "answer"
    if action == "refine" and not has_draft:
        action = "generate"
    return str(turn.get("reply", "")).strip()[:1200], action, str(turn.get("brief", "")).strip()[:1500], reply.cost_rub


EDIT_MODEL = "deepseek-v4.1-flash"
EDIT_OUTPUT_TOKENS = 4000
EDIT_ACTIONS = ("edit", "respec", "ask", "answer")

EDIT_INSTRUCTIONS = """You chat (in Russian) with the owner of a Christmas tree with 400 LEDs on a cone about making a NEW VERSION
of an existing light effect; the original stays as it is. Answer as JSON {"reply", "action", "edits", "feedback"}.

Actions:
- "edit": change the finished frames. "edits" = {"speed": 1.0, "brightness": 1.0, "reverse": false, "spin_turns": 0,
  "recolor": [{"from": "#hex", "to": "#hex"}]}. speed 0.25-4 (>1 faster, 1.5 = noticeably faster), brightness 0.3-1.6
  (perceptual), reverse = play backwards, spin_turns = whole extra turns around the trunk per loop (-4..4, sign =
  direction), recolor = for palette colors to change: "from" exactly one of the measured palette hexes, "to" the new
  color. On LEDs pastel washes out to white: pick saturated targets unless the user wants white. Recolor maps hue
  families and keeps every LED's brightness, so dark stays dark. Leave out what does not change (defaults above).
  Edits apply on top of the current draft if there is one.
- "respec": only if a scene spec is available and the wish cannot be done on frames (add snow, more figures, a new
  scene, a different story). "feedback" = the precise change request for the scene designer.
- "ask": only if the wish is really unclear; one short question.
- "answer": a question that needs no change.
"reply" = one short Russian sentence: what you are about to change."""

EDIT_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "action": {"type": "string", "enum": list(EDIT_ACTIONS)},
        "edits": {"type": "object"},
        "feedback": {"type": "string"},
    },
    "required": ["reply", "action"],
}


def plan_edit(gateway, history, effect_info):
    """(reply, action, edits dict, feedback, cost) for one turn of a new-version chat."""
    transcript = "\n".join(f"{'Пользователь' if role == 'user' else 'Ассистент'}: {text}" for role, text in history)
    request = (f"Effect: {json.dumps(effect_info, ensure_ascii=False)}\n\nChat so far:\n{transcript}\n\n"
               "Plan the next step.")
    reply = gateway.respond(EDIT_MODEL, EDIT_INSTRUCTIONS, request, purpose="tree edit",
                            json_schema=("edit_turn", EDIT_SCHEMA), max_output_tokens=EDIT_OUTPUT_TOKENS)
    try:
        turn = parse_json(reply.text)
    except ValueError:
        return reply.text.strip()[:600] or "Не понял, переформулируй?", "answer", {}, "", reply.cost_rub
    action = turn.get("action") if turn.get("action") in EDIT_ACTIONS else "answer"
    if action == "respec" and not effect_info.get("has_spec"):
        action = "edit"
    edits = turn.get("edits") if isinstance(turn.get("edits"), dict) else {}
    return (str(turn.get("reply", "")).strip()[:600], action, edits, str(turn.get("feedback", "")).strip()[:1000],
            reply.cost_rub)
