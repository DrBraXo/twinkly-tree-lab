"""Show a palette on the tree in realtime mode: each group as height bands, bottom to top, equal LED count.

Usage: python3 -m treelab.tools.palette_show [--host H] [--layout L] <palette module, e.g. hunt_palette> [--seconds 12] [--rounds 3]
The module defines GROUPS = ((group name, ((band name, (r, g, b)), ...)), ...).
Nothing is stored on the tree; the mode and movie that were playing are restored at the end.
"""
import importlib
import time

from treelab.tree_kit import load_layout, normalized_heights
from treelab.tools.common import parse_tree_arguments, tree_parser
from treelab.twinkly_client import TwinklyClient

FRAME_INTERVAL_SECONDS = 1.0


def band_frame(heights, bands):
    order = sorted(range(len(heights)), key=lambda index: heights[index])
    colors = [None] * len(heights)
    for rank, index in enumerate(order):
        colors[index] = bands[rank * len(bands) // len(order)][1]
    return b"".join(bytes(color) for color in colors)


def show(client, frame, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        client.send_rt_frame(frame)
        time.sleep(FRAME_INTERVAL_SECONDS)


def main():
    parser = tree_parser(__doc__.splitlines()[0])
    parser.add_argument("palette")
    parser.add_argument("--seconds", type=float, default=12)
    parser.add_argument("--rounds", type=int, default=3)
    args = parse_tree_arguments(parser)
    module = args.palette if "." in args.palette else f"treelab.effects.{args.palette}"
    groups = importlib.import_module(module).GROUPS
    heights = normalized_heights(load_layout(args.layout))
    frames = [(name, bands, band_frame(heights, bands)) for name, bands in groups]

    client = TwinklyClient(args.host).login()
    playing = client.playing()
    print("was playing:", playing, flush=True)
    try:
        client.set_mode("rt")
        for round_number in range(args.rounds):
            for name, bands, frame in frames:
                print(f"round {round_number + 1}: {name}, bottom to top:",
                      ", ".join(f"{band} {color}" for band, color in bands), flush=True)
                show(client, frame, args.seconds)
    finally:
        client.resume(playing)
        print("restored:", client.playing(), flush=True)


if __name__ == "__main__":
    main()
