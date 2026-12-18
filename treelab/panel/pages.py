"""Start pages: the whole panel at /, one tree at /<tree id> with its own title, icon and manifest,
so each tree can be shared as a link and saved to the Home Screen as its own shortcut."""
import html

HEAD_MARKER = "<!--tree-head-->"
DEFAULT_TITLE = "Ёлки"
TITLE_TAG = f"<title>{DEFAULT_TITLE}</title>"
ALL_TREES_ICON = "all"
TREE_ICONS = ("tree1", "tree2", "tree3", "tree4")
BACKGROUND_COLOR = "#0d0f14"
ICON_SIZES = ((180, ""), (512, "-512"))


def icon_path(icon_id, suffix=""):
    return f"/static/icon-{icon_id}{suffix}.png"


def tree_icon(position):
    """Icons come in a fixed set (static/, drawn by make_icons.py); a tree takes one by its place in the config."""
    return TREE_ICONS[position % len(TREE_ICONS)]


def page_html(template, tree_id=None, title=None, icon_id=ALL_TREES_ICON):
    if HEAD_MARKER not in template or TITLE_TAG not in template:
        raise ValueError("index.html lost its head marker or title")
    name = html.escape(title or DEFAULT_TITLE)
    manifest_path = f"/manifest/{tree_id}.json" if tree_id else "/manifest.json"
    tags = [
        f'<meta name="panel-tree" content="{html.escape(tree_id)}">' if tree_id else None,
        f'<meta name="apple-mobile-web-app-title" content="{name}">',
        '<meta name="apple-mobile-web-app-capable" content="yes">',
        '<meta name="mobile-web-app-capable" content="yes">',
        '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">',
        f'<link rel="apple-touch-icon" href="{icon_path(icon_id)}">',
        f'<link rel="manifest" href="{manifest_path}">',
    ]
    page = template.replace(TITLE_TAG, f"<title>{name}</title>", 1)
    return page.replace(HEAD_MARKER, "\n".join(tag for tag in tags if tag), 1)


def manifest(tree_id=None, title=None, icon_id=ALL_TREES_ICON):
    return {
        "name": f"Ёлка: {title}" if title else DEFAULT_TITLE,
        "short_name": title or DEFAULT_TITLE,
        "start_url": f"/{tree_id}" if tree_id else "/",
        "scope": "/",
        "display": "standalone",
        "background_color": BACKGROUND_COLOR,
        "theme_color": BACKGROUND_COLOR,
        "icons": [{"src": icon_path(icon_id, suffix), "sizes": f"{size}x{size}", "type": "image/png"}
                  for size, suffix in ICON_SIZES],
    }
