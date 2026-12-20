"""Local-only node lifecycle commands."""

import argparse
import json
import os
import sys
from pathlib import Path

import uvicorn
from sqlalchemy.exc import SQLAlchemyError

from backend.api.node import create_app
from backend.journal.service import Journal
from backend.persistence.sqlite import SQLiteStore
from backend.reservations.service import Reservations
from backend.runtime.identity import Identity, provision_demo
from backend.transfers.delivery import Loopback
from backend.transfers.service import Transfers


def peer_ports(entries: list[str], identity: Identity) -> dict[str, int]:
    ports: dict[str, int] = {}
    peers = {n.node_id for n in identity.genesis.nodes} - {identity.grant.node_id}
    for entry in entries:
        node, _, number = entry.partition("=")
        port = int(number)
        if node not in peers or node in ports or not 1 <= port <= 65535:
            raise ValueError("invalid peer route")
        ports[node] = port
    return ports


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo").add_argument("directory", type=Path)
    for name in ("init", "serve"):
        sub = commands.add_parser(name)
        sub.add_argument("--node", required=True)
        for flag in ("--home", "--manifest", "--key"):
            sub.add_argument(flag, required=True, type=Path)
        if name == "serve":
            sub.add_argument("--port", required=True, type=int)
            sub.add_argument("--peer", action="append", default=[], metavar="NODE=PORT")
    args = parser.parse_args()
    try:
        if args.command == "demo":
            provision_demo(args.directory)
            print(json.dumps({"event": "demo_created"}))
            return 0
        identity = Identity.load(args.manifest, args.node, args.key)
        store = SQLiteStore.open(args.home, identity, initialize=args.command == "init")
        try:
            print(
                json.dumps(
                    {
                        "event": "storage_ready",
                        "node_id": args.node,
                        "genesis_sha256": identity.digest,
                    }
                ),
                flush=True,
            )
            if args.command == "serve":
                if not 1 <= args.port <= 65535:
                    parser.error("invalid port")
                routes = peer_ports(args.peer, identity)
                network = Loopback(routes)
                uvicorn.run(
                    create_app(
                        identity,
                        store,
                        Reservations(store),
                        os.getenv("PARADOX_WRITE_TOKEN"),
                        Transfers(store),
                        network,
                        Journal(store),
                        exchange=network,
                        peers=tuple(sorted(routes)),
                    ),
                    host="127.0.0.1",
                    port=args.port,
                    proxy_headers=False,
                    access_log=False,
                )
        finally:
            store.close()
    except (OSError, ValueError, SQLAlchemyError) as exc:
        print(
            json.dumps({"event": "startup_failed", "error": type(exc).__name__}),
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
