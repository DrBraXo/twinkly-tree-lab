"""The scene language an LLM writes for the tree, and its validation.

Every knob is a share 0..1 that the renderer maps into a range proven safe on the real tree, so a spec can ask
for "fast" or "big" but never for a whole-tree flash, a pattern finer than the LED rows or an unloopable motion.
normalize() fixes what it safely can (clamps, defaults) and returns hard errors for the model to correct.
"""
import re

MIN_SECONDS = 32
MAX_SECONDS = 96
SCENE_SECONDS = (6, 30)
MAX_SCENES = 6
MAX_LAYERS = 5
MAX_PALETTE = 10
MAX_COUNT = 8
MOVIE_NAME_LENGTH = 14
TITLE_LENGTH = 48

COLOR_KINDS = ("glow", "muted", "white")
BACKGROUND_TYPES = ("gradient", "flow", "spin", "plasma", "solid")
SOLID_SHAPES = ("tetrahedron", "octahedron", "cube")
FLOW_DIRECTIONS = ("up", "down", "around")
LAYER_TYPES = ("walkers", "sparkles", "particles", "rings", "beam", "towers", "wave", "bursts", "spheres", "lightning",
               "contagion")
PARTICLE_DIRECTIONS = ("up", "down")
RING_MOTIONS = ("rise", "fall", "tilt")
SPIN_DIRECTIONS = ("cw", "ccw")
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")

LAYER_DEFAULTS = {
    "walkers": {"color": None, "count": 1, "size": 0.5, "height": 0.4, "height_wobble": 0.2, "speed": 0.4,
                "direction": "cw", "trail": 0.4, "jumps": 0, "pulse": 0.0, "ripple_color": None},
    "sparkles": {"colors": None, "density": 0.5, "lifetime": 0.5},
    "particles": {"color": None, "direction": "up", "density": 0.5, "speed": 0.5, "size": 0.4},
    "rings": {"color": None, "count": 1, "motion": "rise", "speed": 0.4, "width": 0.4},
    "beam": {"color": None, "count": 1, "speed": 0.3, "width": 0.4, "strength": 0.5, "direction": "cw"},
    "towers": {"colors": None, "count": 6, "height": 0.7, "grow": 0.5},
    "wave": {"color": None, "direction": "up", "speed": 0.4, "width": 0.4, "strength": 0.7},
    "bursts": {"colors": None, "rate": 0.4, "size": 0.5},
    "spheres": {"colors": None, "count": 3, "speed": 0.4, "width": 0.4},
    "lightning": {"color": None, "rate": 0.3},
    "contagion": {"color": None, "recovered_color": None, "count": 1, "speed": 0.4},
}
COUNT_KEYS = {"count": (1, MAX_COUNT), "jumps": (0, 4)}
OPTIONAL_COLOR_KEYS = ("ripple_color", "recovered_color")


class SpecError(ValueError):
    def __init__(self, errors):
        super().__init__("; ".join(errors))
        self.errors = errors


def _share(value, default):
    try:
        return min(1.0, max(0.0, float(value)))
    except (TypeError, ValueError):
        return default


def _count(value, low, high, default):
    try:
        return min(high, max(low, int(round(float(value)))))
    except (TypeError, ValueError):
        return default


def _movie_name(raw, title):
    ascii_name = re.sub(r"[^A-Za-z0-9 :_-]", "", str(raw or "")).strip() or re.sub(r"[^A-Za-z0-9 ]", "", title).strip()
    return (ascii_name or "AI effect")[:MOVIE_NAME_LENGTH].strip()


def _palette(raw, errors):
    palette = {}
    for entry in (raw or [])[:MAX_PALETTE]:
        name = str(entry.get("name", "")).strip() if isinstance(entry, dict) else ""
        color = str(entry.get("hex", "")).strip() if isinstance(entry, dict) else ""
        if not name or not HEX_COLOR.match(color):
            errors.append(f"palette entry {entry!r}: needs a name and a #rrggbb hex")
            continue
        kind = entry.get("kind") if entry.get("kind") in COLOR_KINDS else "glow"
        natural = max(int(color[index:index + 2], 16) for index in (1, 3, 5)) / 255
        palette[name] = {"hex": color.lower(), "kind": kind, "brightness": _share(entry.get("brightness"), natural)}
    if len(palette) < 2:
        errors.append("palette needs at least 2 valid colors")
    return palette


def _color_ref(value, palette, where, errors, optional=False):
    if value is None and optional:
        return None
    if value not in palette:
        errors.append(f"{where}: color {value!r} is not in the palette ({', '.join(palette)})")
        return None
    return value


def _color_list(values, palette, where, errors):
    names = [value for value in (values if isinstance(values, list) else [values]) if value is not None]
    known = [name for name in names if name in palette]
    if not known:
        errors.append(f"{where}: needs palette colors, got {values!r}")
    elif len(known) < len(names):
        errors.append(f"{where}: unknown colors {[name for name in names if name not in palette]!r}")
    return known


def _background(raw, palette, where, errors):
    raw = raw if isinstance(raw, dict) else {}
    kind = raw.get("type")
    if kind not in BACKGROUND_TYPES:
        errors.append(f"{where}.background.type must be one of {BACKGROUND_TYPES}, got {kind!r}")
        return None
    if kind == "gradient":
        stops = []
        for stop in raw.get("stops") or []:
            if isinstance(stop, (list, tuple)) and len(stop) == 2:
                color = _color_ref(stop[1], palette, f"{where}.background.stops", errors)
                if color:
                    stops.append((_share(stop[0], 0.0), color))
        if not stops:
            errors.append(f"{where}.background.stops needs [height 0..1, palette color] pairs")
        return {"type": kind, "stops": sorted(stops), "texture": _share(raw.get("texture"), 0.3),
                "texture_speed": _share(raw.get("texture_speed"), 0.3)}
    colors = _color_list(raw.get("colors"), palette, f"{where}.background.colors", errors)
    if kind == "plasma":
        return {"type": kind, "colors": colors, "speed": _share(raw.get("speed"), 0.4), "scale": _share(raw.get("scale"), 0.5)}
    if kind == "solid":
        shape = raw.get("shape") if raw.get("shape") in SOLID_SHAPES else "tetrahedron"
        return {"type": kind, "colors": colors, "shape": shape, "speed": _share(raw.get("speed"), 0.4),
                "size": _share(raw.get("size"), 0.5)}
    if kind == "flow":
        direction = raw.get("direction") if raw.get("direction") in FLOW_DIRECTIONS else "up"
        return {"type": kind, "colors": colors, "direction": direction, "speed": _share(raw.get("speed"), 0.4),
                "scale": _share(raw.get("scale"), 0.5)}
    direction = raw.get("direction") if raw.get("direction") in SPIN_DIRECTIONS else "cw"
    return {"type": kind, "colors": colors, "speed": _share(raw.get("speed"), 0.4), "tilt": _share(raw.get("tilt"), 0.4),
            "direction": direction}


def _layer(raw, palette, where, errors):
    kind = raw.get("type") if isinstance(raw, dict) else None
    if kind not in LAYER_TYPES:
        errors.append(f"{where}.type must be one of {LAYER_TYPES}, got {kind!r}")
        return None
    layer = {"type": kind}
    for key, default in LAYER_DEFAULTS[kind].items():
        value = raw.get(key, default)
        if key in ("color",):
            layer[key] = _color_ref(value, palette, f"{where}.{key}", errors)
        elif key in OPTIONAL_COLOR_KEYS:
            layer[key] = _color_ref(value, palette, f"{where}.{key}", errors, optional=True)
        elif key == "colors":
            layer[key] = _color_list(value, palette, f"{where}.colors", errors)
        elif key in COUNT_KEYS:
            layer[key] = _count(value, *COUNT_KEYS[key], default)
        elif key == "direction":
            allowed = PARTICLE_DIRECTIONS if kind in ("particles", "wave") else SPIN_DIRECTIONS
            layer[key] = value if value in allowed else default
        elif key == "motion":
            layer[key] = value if value in RING_MOTIONS else default
        else:
            layer[key] = _share(value, default)
    return layer


def normalize(raw):
    """A clean spec from model output, or SpecError listing what the model has to fix."""
    if not isinstance(raw, dict):
        raise SpecError(["the answer must be a JSON object"])
    errors = []
    title = str(raw.get("title") or "").strip()[:TITLE_LENGTH] or "Без названия"
    palette = _palette(raw.get("palette"), errors)
    scenes = []
    for index, scene in enumerate((raw.get("scenes") or [])[:MAX_SCENES]):
        where = f"scenes[{index}]"
        if not isinstance(scene, dict):
            errors.append(f"{where} must be an object")
            continue
        seconds = _count(scene.get("seconds"), *SCENE_SECONDS, 12)
        layers = [_layer(layer, palette, f"{where}.layers[{number}]", errors)
                  for number, layer in enumerate((scene.get("layers") or [])[:MAX_LAYERS])]
        scenes.append({"name": str(scene.get("name") or f"scene {index + 1}")[:40],
                       "seconds": seconds,
                       "background": _background(scene.get("background"), palette, where, errors),
                       "layers": [layer for layer in layers if layer]})
    if not scenes:
        errors.append("scenes: at least one scene is required")
    if errors:
        raise SpecError(errors)
    scenes = _fit_duration(scenes)
    return {"title": title, "movie_name": _movie_name(raw.get("movie_name"), title),
            "description": str(raw.get("description") or "").strip()[:200], "palette": palette, "scenes": scenes}


def _fit_duration(scenes):
    """Scales scene lengths so the loop is MIN..MAX seconds; whole seconds keep frame math exact."""
    total = sum(scene["seconds"] for scene in scenes)
    target = min(MAX_SECONDS, max(MIN_SECONDS, total))
    if target == total:
        return scenes
    scaled = [dict(scene, seconds=max(SCENE_SECONDS[0], round(scene["seconds"] * target / total))) for scene in scenes]
    overshoot = sum(scene["seconds"] for scene in scaled) - MAX_SECONDS
    if overshoot > 0:
        longest = max(range(len(scaled)), key=lambda index: scaled[index]["seconds"])
        scaled[longest] = dict(scaled[longest], seconds=scaled[longest]["seconds"] - overshoot)
    return scaled


def total_seconds(spec):
    return sum(scene["seconds"] for scene in spec["scenes"])
