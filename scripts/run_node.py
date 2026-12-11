"""Run a volunteer node over HTTP so peers can sync from it.

    .venv/bin/python scripts/run_node.py --data ./shelf --port 8788

Peers then pull with:
    .venv/bin/python -m cypherlibrary.cli --data ./other sync http://<host>:8788
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cypherlibrary import Node


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a CypherLibrary volunteer node.")
    parser.add_argument("--data", default="./cypherlibrary-data", help="node data directory")
    parser.add_argument("--name", default="my-shelf", help="node name shown to peers")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    args = parser.parse_args()

    node = Node(name=args.name, path=args.data)
    print(f"{node.name}: {node.stats()}")
    node.serve(host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
