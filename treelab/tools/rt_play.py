"""Play a movie on the tree in realtime mode, streamed frame by frame from this Mac: nothing is stored.

Usage: python3 -m treelab.tools.rt_play [--host H] [--layout L] movie.bin [--loops 1] [--fps 15]
Try an effect live before it takes a slot in the tree's memory. Frames go over UDP on the movie's clock and late
ones are skipped, so the timing stays true; the mode and movie that were playing come back at the end.
The first frame also goes over HTTP: if the UDP stream is ever refused, the tree holds that frame, not darkness.
"""
import time

from treelab.tree_kit import load_layout
from treelab.tools.common import parse_tree_arguments, tree_parser
from treelab.twinkly_client import TwinklyClient

BYTES_PER_LED = 3
DEFAULT_FPS = 15


def read_frames(path, led_count):
    data = open(path, "rb").read()
    frame_size = led_count * BYTES_PER_LED
    if len(data) % frame_size:
        raise SystemExit(f"{path}: {len(data)} bytes is not a whole number of {led_count}-LED frames")
    return [data[offset:offset + frame_size] for offset in range(0, len(data), frame_size)]


def stream(client, frames, fps, loops):
    """Sends frames on the movie's clock, skipping the ones that are already late; returns (sent, skipped)."""
    total = len(frames) * loops
    start = time.monotonic()
    index = sent = skipped = 0
    client.send_rt_frame(frames[0])
    while index < total:
        client.send_rt_udp(frames[index % len(frames)])
        sent += 1
        due = int((time.monotonic() - start) * fps)
        following = max(index + 1, due)
        skipped += following - index - 1
        index = following
        wait = start + index / fps - time.monotonic()
        if wait > 0:
            time.sleep(wait)
    return sent, skipped


def main():
    parser = tree_parser(__doc__.splitlines()[0])
    parser.add_argument("movie")
    parser.add_argument("--loops", type=int, default=1)
    parser.add_argument("--fps", type=int, default=DEFAULT_FPS)
    args = parse_tree_arguments(parser)
    frames = read_frames(args.movie, len(load_layout(args.layout)))

    client = TwinklyClient(args.host).login()
    playing = client.playing()
    print("was playing:", playing, flush=True)
    try:
        client.set_mode("rt")
        sent, skipped = stream(client, frames, args.fps, args.loops)
        print(f"sent {sent} frames, skipped {skipped} late ones", flush=True)
    finally:
        client.resume(playing)
        print("restored:", client.playing(), flush=True)


if __name__ == "__main__":
    main()
