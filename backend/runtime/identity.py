"""Trusted local provisioning and deterministic manifest binding."""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.domain import Genesis, Grant


class BindingError(ValueError):
    """Refuse to run with an inconsistent identity or storage binding."""


def unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise BindingError("duplicate manifest field")
    return fields


def canonical(manifest: Genesis) -> str:
    data = manifest.model_dump(mode="json")
    data["nodes"].sort(key=lambda item: item["node_id"])
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


@dataclass(frozen=True)
class Identity:
    genesis: Genesis
    grant: Grant
    signing_key: Ed25519PrivateKey = field(repr=False, compare=False)

    @property
    def digest(self) -> str:
        return hashlib.sha256(canonical(self.genesis).encode()).hexdigest()

    @classmethod
    def load(cls, manifest: Path, node_id: str, key: Path) -> "Identity":
        data = json.loads(manifest.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
        genesis = Genesis.model_validate_json(json.dumps(data))
        grant = next((n for n in genesis.nodes if n.node_id == node_id), None)
        if grant is None:
            raise BindingError("unknown node")
        private = Ed25519PrivateKey.from_private_bytes(key.read_bytes())
        if private.public_key().public_bytes_raw().hex() != grant.public_key:
            raise BindingError("key does not match registry")
        return cls(genesis, grant, private)


def provision_demo(directory: Path) -> None:
    """Create a new trusted local lab without overwriting any previous keys."""
    directory.mkdir(mode=0o700, parents=True)
    grants = []
    for node_id in "ABC":
        private = Ed25519PrivateKey.generate()
        key = directory / f"{node_id}.key"
        key.touch(mode=0o600, exist_ok=False)
        key.write_bytes(private.private_bytes_raw())
        grants.append(
            Grant(
                node_id=node_id,
                public_key=private.public_key().public_bytes_raw().hex(),
                amount=4,
            )
        )
    genesis = Genesis(cluster_id="lab", resource_id="seat", capacity=12, nodes=tuple(grants))
    (directory / "genesis.json").write_text(canonical(genesis), encoding="utf-8")
