"""Upload a generated movie to the tree and play it.

Usage: python3 -m treelab.tools.upload [--host H] [--layout L] movie.bin "Name" [--fps 15] [--no-play]
Never deletes: the API can only wipe all movies at once, that is a separate, deliberate step.
"""
import sys

from treelab.tree_kit import load_layout
from treelab.tools.common import parse_tree_arguments, tree_parser
from treelab.twinkly_client import TwinklyClient

BYTES_PER_LED = 3
DEFAULT_FPS = 15


def main():
    parser = tree_parser(__doc__.splitlines()[0])
    parser.add_argument("movie")
    parser.add_argument("name")
    parser.add_argument("--fps", type=int, default=DEFAULT_FPS)
    parser.add_argument("--no-play", action="store_true")
    args = parse_tree_arguments(parser)

    led_count = len(load_layout(args.layout))
    data = open(args.movie, "rb").read()
    frame_size = led_count * BYTES_PER_LED
    if len(data) % frame_size:
        sys.exit(f"{args.movie}: {len(data)} bytes is not a whole number of {led_count}-LED frames")
    frames = [data[offset:offset + frame_size] for offset in range(0, len(data), frame_size)]

    client = TwinklyClient(args.host).login()
    library = client.get("movies")
    if any(movie["name"] == args.name for movie in library["movies"]):
        sys.exit(f"a movie named {args.name!r} is already on the tree")
    if len(frames) > library["available_frames"]:
        sys.exit(f"need {len(frames)} frames, tree has {library['available_frames']} free; free space with delete_all_movies first")

    created = client.upload_movie(args.name, frames, args.fps)
    if not args.no_play:
        client.play_movie(created["id"])
    library = client.get("movies")
    print("movies:", [(movie["id"], movie["name"], movie["frames_number"], movie["fps"]) for movie in library["movies"]])
    print("available frames:", library["available_frames"], "| current:", client.get("movies/current")["name"])


if __name__ == "__main__":
    main()
