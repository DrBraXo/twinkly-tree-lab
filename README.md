# twinkly-tree-lab

**3D light effects for Twinkly Christmas trees and garlands**: an effect engine that knows where every LED hangs,
ten hand-made effects, a gallery of 80+ more, command-line tools for the Twinkly local API (xled) and a web remote
for your phone. An AI effect designer that makes a new effect from a few words is there too, and fully optional.

[Русская версия](README.ru.md) · Works with Twinkly Strings and other Twinkly lights mapped in 3D with the Twinkly app.

<table>
<tr>
<td align="center"><img src="docs/previews/lotr_ring.gif" width="300" alt="The One Ring circles the tree, its letters wake in fire"><br><b>The One Ring</b></td>
<td align="center"><img src="docs/previews/hunt_dark_sight.gif" width="300" alt="Grey world, an orange bounty hunter walks around the tree"><br><b>Dark Sight (Hunt: Showdown)</b></td>
</tr>
<tr>
<td align="center"><img src="docs/previews/lotr_eye.gif" width="300" alt="A burning eye at the top of the tree searches around it"><br><b>The Eye</b></td>
<td align="center"><img src="docs/previews/medium_rare.gif" width="300" alt="A steak's doneness rings in pink, then rosemary green"><br><b>Medium rare, by the AI designer</b></td>
</tr>
</table>

The previews are drawn the way the web remote shows them: the real 3D LED map of a 400-LED Twinkly tree,
slowly turning, back LEDs dimmed. The last one was made by the optional AI designer from a single message:
"a tree for the medium rare steak I'm about to cook with rosemary".

## What is inside

- **Engine** (`treelab/tree_kit.py`, `treelab/engine/`): LED map loading, heights and angles around the trunk,
  periodic 1D/2D/3D noise for seamless loops, LED-correct color (gamma, white handling), and a declarative scene
  renderer: backgrounds (gradient, flow, spin, plasma) plus layers (walkers, sparkles, particles, rings, beams,
  towers, waves, bursts, spheres, lightning, contagion) with scene-to-scene transitions.
- **Effects** (`treelab/effects/`): hand-written stories in light, each a seamless loop at 15 fps.
- **Gallery** (`treelab/gallery/`): 16 presets, 10 effects after Matt Parker's 2020 tree, importers for Matt Parker's
  2021 animations (18) and the xled_plus effects (35), all re-rendered for *your* LED map.
- **Tools** (`treelab/tools/`): capture the map, render, preview, measure, play live without storing, upload, wipe.
- **Web remote** (`treelab/panel/`): pick an effect, switch the tree on and off, preview any effect in the browser on
  the real map, one link and Home Screen shortcut per tree. Stdlib only, runs fine on a 2010 Mac mini.
- **AI designer, optional** (`treelab/panel/llm/`): a chat that researches the topic, takes brand colors from the
  official site or game screenshots, designs a scene spec and renders it; also edits any effect by words
  ("faster", "in other colors", "add snow"). Without an `llm` section in the config none of it is even imported.

## Effects

| Effect | Length | What happens |
|---|---|---|
| `lotr` Middle-earth | 180 s | The Shire with Gandalf's fireworks, the One Ring, Lothlórien and the Phial, the Balrog, the Eye, Helm's Deep at dawn, Mount Doom, the Grey Havens |
| `beer` A glass of beer | 76 s | Empty glass, golden stream, foam to the brim, it settles, bubbles, sips with lacing, the next glass |
| `hunt` Hunt: Showdown | 96 s | Bayou haze, Dark Sight with bounty hunters walking around the tree, clues, blood |
| `rtr` Rise to Ruins | 96 s | The game's map through a day, corruption, a night attack, purification, winter and spring rain |
| `gpf` Figure skating final | 96 s | Neon towers, a pair with ribbon trails, a spin, jumps with landing rings, sequins |
| `bf6` Battlefield 6 | 64 s | Fire glow from below, neon haze, gunfire sparkle, a jet passing |
| `tennis` Tennis | 64 s | A yellow ball in a rally over a blue hard court, white court lines |
| `crowd` Crowd wave | 64 s | A pink-orange-yellow wave rising through a violet base |
| `fire_violet` Violet fire | 96 s | Embers below, flames rising, violet tips at the top |
| `fire` Fire | 8 s | The smallest complete example of an effect |

Fan effects: they borrow palettes and motifs, no artwork. Not affiliated with any of the rights holders.

## Quick start

Python 3.9+, no dependencies for the core; Pillow only for pictures (preview PNGs, GIFs, game screenshots).

```bash
git clone https://github.com/DrBraXo/twinkly-tree-lab.git
cd twinkly-tree-lab
```

1. Map the tree in the Twinkly app (Layout, 3D), then save the map:

```bash
python3 -m treelab.tools.capture_layout --host 192.168.1.50 --out living_room/layout.json
```

2. Render the effects for that map (each movie is made for one map: on another tree the light lands in the wrong places):

```bash
python3 -m treelab.tools.render_library --layout living_room/layout.json --out living_room/library
```

3. Try one live without storing it, or upload it:

```bash
python3 -m treelab.tools.rt_play --host 192.168.1.50 --layout living_room/layout.json living_room/library/beer.bin
```

```bash
python3 -m treelab.tools.upload --host 192.168.1.50 --layout living_room/layout.json living_room/library/beer.bin "Beer"
```

`TWINKLY_HOST` and `TWINKLY_LAYOUT` save typing the flags. Other tools: `preview` (PNG stills), `make_gif`,
`measure` (brightness, whiteness, smoothness, loop seam), `palette_show` (a palette as bands, live), `wipe`.

## Web remote

```bash
cp examples/trees.example.json trees.json
```

Point `host` and the paths at your tree, render the galleries you want (below), then:

```bash
python3 -m treelab.panel.server --config trees.json --port 8090
```

Open `http://<this computer>:8090`. `/` lists every tree; `/<tree id>` shows one tree only, with its own title and
icon, so it can be shared as a link and saved to a phone's Home Screen. Playing an effect wipes the tree's movie
memory first (the API cannot delete a single movie), then uploads and plays: 15–60 s depending on length.
There is no login: run it on your home network only.

Galleries, each rendered into a folder with an `index.json` the panel reads:

```bash
python3 -m treelab.gallery.render_specs presets --layout living_room/layout.json --out living_room/presets
```

```bash
python3 -m treelab.gallery.render_specs matt_parker_2020 --layout living_room/layout.json --out living_room/matt_parker_2020
```

```bash
git clone https://github.com/standupmaths/xmastree2021 /tmp/xmastree2021 && python3 -m treelab.gallery.import_matt_parker_2021 /tmp/xmastree2021 --layout living_room/layout.json --out living_room/matt_parker_2021
```

```bash
git clone https://github.com/Anders-Holst/xled_plus /tmp/xled_plus && python3 -m treelab.gallery.render_xled_plus /tmp/xled_plus --layout living_room/layout.json --out living_room/xled_plus
```

The panel's interface is in Russian for now.

## Optional: the AI effect designer

Add an `llm` section to the config (see `examples/trees.llm.example.json`) and an API key, and the remote gets a
chat: describe an effect, attach a picture for the mood, answer up to three questions, get a draft to preview and
play, edit it by words, save it. Every effect also gets a "new version" button. It uses Yandex AI Studio
(Responses API with web search; DeepSeek by default), keeps a spend log and a daily cap in rubles.

```bash
export YANDEX_API_KEY=...
```

Without the section the remote is a plain remote and the `treelab.panel.llm` package is never imported.

## Writing an effect

An effect is a script that takes a layout and writes raw frames: 3 bytes (R, G, B) per LED, LEDs in map order,
frames back to back, 15 fps. Start from `treelab/effects/fire.py`. The building blocks in `tree_kit.py`:
`normalized_heights`, `angle_turns`, `cone_radius_by_height` and `on_cone` to place things on the tree's surface,
periodic `Noise1D/2D/3D` sampled with the loop phase so the end meets the start, `led_value` and
`fade_through_dark` for colors that read right on LEDs. Check it with `measure`, look at it with `preview` or
`make_gif`, then `rt_play` it on the tree before uploading. Add it to `treelab/effects/library.py` to render it
with the others.

Declarative effects need no code: a scene spec (JSON) is rendered by `treelab/engine/scene_renderer.py`; see
`treelab/gallery/presets_specs.json` for 16 examples and `treelab/engine/effect_spec.py` for every field.

## Twinkly local API notes

Learned the hard way on Twinkly Strings 400 (TWS400STP), firmware 2.9 and 2.11:

- A new login revokes the previous token: two programs talking to one tree log each other out. The panel logs in
  again on 401 and retries an upload from the start.
- Movies cannot be deleted one by one, only all at once, and only outside movie mode.
- Memory holds 3382 frames of 400 LEDs in total; movie names over 14 characters are refused.
- Playback tops out at about 15 fps whatever the movie says.
- The five built-in effects switch with `led/effects/current` without touching movie memory.
- Realtime frames over UDP (port 7777) need fragments of 900 bytes on these trees.

## Tests

```bash
python3 -m unittest discover tests
```

Tests that touch pictures need Pillow.

## Credits and license

MIT, see [LICENSE](LICENSE). Matt Parker's [xmastree2020](https://github.com/standupmaths/xmastree2020) and
[xmastree2021](https://github.com/standupmaths/xmastree2021), Anders Holst's
[xled_plus](https://github.com/Anders-Holst/xled_plus) (all MIT) are read from your own checkout; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Twinkly is a trademark of LEDWORKS; this project is not
affiliated with or endorsed by them. `examples/sample_layout.json` is a real 3D map of a 400-LED tree, used by the
tests and the previews.
