"""Shared command-line bits: which tree to talk to and which LED map to use."""
import argparse
import os

HOST_ENVIRONMENT = "TWINKLY_HOST"
LAYOUT_ENVIRONMENT = "TWINKLY_LAYOUT"
DEFAULT_LAYOUT = "layout.json"


def add_tree_arguments(parser, host=True, layout=True):
    """--host (or TWINKLY_HOST) and --layout (or TWINKLY_LAYOUT, else ./layout.json)."""
    if host:
        parser.add_argument("--host", default=os.environ.get(HOST_ENVIRONMENT),
                            help=f"the tree's IP address or name; default ${HOST_ENVIRONMENT}")
    if layout:
        parser.add_argument("--layout", default=os.environ.get(LAYOUT_ENVIRONMENT, DEFAULT_LAYOUT),
                            help=f"the LED map from capture_layout; default ${LAYOUT_ENVIRONMENT} or {DEFAULT_LAYOUT}")
    return parser


def parse_tree_arguments(parser):
    args = parser.parse_args()
    if hasattr(args, "host") and not args.host:
        parser.error(f"say which tree: --host 192.168.1.50 or {HOST_ENVIRONMENT}=192.168.1.50")
    return args


def tree_parser(description, host=True, layout=True):
    return add_tree_arguments(argparse.ArgumentParser(description=description), host, layout)
