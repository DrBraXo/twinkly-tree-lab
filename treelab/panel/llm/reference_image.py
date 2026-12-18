"""A picture the user attaches as the vibe reference: checked data URL plus the palette the browser measured on it."""
import base64
import binascii
import re

from treelab.panel.llm.effect_generation import GenerationError

DATA_URL = re.compile(r"^data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/=]+)$")
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_IMAGE_BYTES = 1_500_000
MAX_PALETTE_COLORS = 8
SIGNATURES = {"jpeg": (b"\xff\xd8\xff",), "png": (b"\x89PNG\r\n\x1a\n",), "webp": (b"RIFF",)}
EXTENSIONS = {"jpeg": "jpg", "png": "png", "webp": "webp"}


def parse_reference(image, palette):
    """{"image": data URL, "data": bytes, "extension", "palette": [{"hex", "share"}]} or None without a picture."""
    if not image:
        return None
    match = DATA_URL.match(str(image))
    if not match:
        raise GenerationError("картинка должна быть JPEG, PNG или WebP")
    kind, encoded = match.groups()
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as error:
        raise GenerationError("картинка повреждена") from error
    if len(data) > MAX_IMAGE_BYTES:
        raise GenerationError(f"картинка больше {MAX_IMAGE_BYTES // 1000} КБ")
    if not data.startswith(SIGNATURES[kind]) or (kind == "webp" and data[8:12] != b"WEBP"):
        raise GenerationError("файл не похож на картинку")
    return {"image": image, "data": data, "extension": EXTENSIONS[kind], "palette": _palette(palette)}


def _palette(raw):
    colors = []
    for entry in (raw if isinstance(raw, list) else [])[:MAX_PALETTE_COLORS]:
        if not isinstance(entry, dict) or not HEX_COLOR.match(str(entry.get("hex", ""))):
            continue
        try:
            share = min(1.0, max(0.0, float(entry.get("share", 0))))
        except (TypeError, ValueError):
            continue
        colors.append({"hex": entry["hex"].lower(), "share": round(share, 3)})
    return colors
