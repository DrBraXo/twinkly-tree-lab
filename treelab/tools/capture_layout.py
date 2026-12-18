"""Save the tree's 3D LED map (made with the Twinkly app's mapping) as layout.json for every other tool.

Usage: python3 -m treelab.tools.capture_layout --host 192.168.1.50 [--out layout.json]
The map must be a 3D one: map the tree in the Twinkly app first (Layout, 3D). A 2D or synthesized map still
saves, with a warning, but effects that walk around the trunk need real 3D coordinates.
"""
import json
import sys

from treelab.tools.common import parse_tree_arguments, tree_parser
from treelab.twinkly_client import TwinklyClient


def main():
    parser = tree_parser(__doc__.splitlines()[0], layout=False)
    parser.add_argument("--out", default="layout.json")
    args = parse_tree_arguments(parser)
    client = TwinklyClient(args.host).login()
    gestalt = client.get("gestalt")
    layout = client.get("led/layout/full")
    points = [[point["x"], point["y"], point["z"]] for point in layout["coordinates"]]
    if len(points) != gestalt["number_of_led"]:
        sys.exit(f"the map has {len(points)} points for {gestalt['number_of_led']} LEDs: map the tree again in the app")
    with open(args.out, "w") as layout_file:
        json.dump(points, layout_file)
    print(f"{gestalt['device_name']} ({gestalt['product_code']}): {len(points)} LEDs, "
          f"map source {layout.get('source')}, saved to {args.out}")
    if layout.get("source") != "3d" or layout.get("synthesized"):
        print("warning: not a measured 3D map; map the tree in the Twinkly app (3D) for effects to sit right")


if __name__ == "__main__":
    main()
