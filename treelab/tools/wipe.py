"""Wipe every movie on the tree: the API cannot delete a single movie, only all of them at once.

Usage: python3 -m treelab.tools.wipe [--host H] --yes
This also removes movies added from the Twinkly app; the list is printed first and nothing happens without --yes.
"""
import sys

from treelab.tools.common import parse_tree_arguments, tree_parser
from treelab.twinkly_client import TwinklyClient


def main():
    parser = tree_parser(__doc__.splitlines()[0], layout=False)
    parser.add_argument("--yes", action="store_true", help="really wipe")
    args = parse_tree_arguments(parser)
    client = TwinklyClient(args.host).login()
    movies = client.get("movies")["movies"]
    print("on the tree:", [(movie["id"], movie["name"], movie["frames_number"]) for movie in movies])
    if not args.yes:
        sys.exit("nothing wiped: add --yes to remove all of them")
    client.set_mode("effect")
    client.delete_all_movies()
    print("wiped, free frames:", client.get("movies")["available_frames"])


if __name__ == "__main__":
    main()
