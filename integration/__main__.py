"""Run only against a fresh, uniquely named Compose project."""

import json
import os
import secrets
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from backend.runtime.identity import provision_demo

ROOT = Path(__file__).resolve().parents[1]


def check(ok: bool, message: str) -> None:
    if not ok:
        raise RuntimeError(message)


def eventually(test: Callable[[], bool], description: str) -> None:
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            if test():
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.4)
    raise TimeoutError(description)


class Cluster:
    def __init__(self) -> None:
        self.project = "paradox" + secrets.token_hex(6)
        self.folder = ROOT / "data" / self.project
        self.folder.mkdir(mode=0o700, parents=True)
        keys = self.folder / "keys"
        provision_demo(keys)
        # A capability-free container cannot read a runner-owned 0600 bind mount.
        # Both enclosing directories stay owner-only on the host.
        self.mount_group = str((keys / "A.key").stat().st_gid)
        if os.name == "posix":
            for name in "ABC":
                (keys / f"{name}.key").chmod(0o640)
        self.public = self.folder / "public"
        self.public.mkdir()
        (keys / "genesis.json").replace(self.public / "genesis.json")
        token = secrets.token_urlsafe(32)
        (self.public / "token").write_text(token)
        (self.public / "phase").write_text("isolated")
        self.client = httpx.Client(
            headers={"Authorization": "Bearer " + token}, trust_env=False
        )
        self.urls: dict[str, str] = {}
        self.samples: list[dict[str, Any]] = []

    def compose(self, *args: str) -> str:
        return subprocess.run(
            ["docker", "compose", "-p", self.project, "-f", "compose.yaml", *args],
            env={
                **os.environ,
                "LAB_DIR": self.folder.as_posix(),
                "LAB_MOUNT_GID": self.mount_group,
            },
            cwd=ROOT,
            check=True,
            stdout=subprocess.PIPE,
            text=True,
            timeout=180,
        ).stdout.strip()

    def call(
        self, n: str, path: str, body: dict[str, Any] | None = None, expected: int = 200
    ) -> dict[str, Any]:
        response = self.client.request(
            "GET" if body is None else "POST", self.urls[n] + path, json=body
        )
        if expected < 400:
            response.raise_for_status()
        check(response.status_code == expected, f"{path} returned {response.status_code}")
        return dict(response.json())

    def connect(self) -> None:
        for n in "ABC":
            address = self.compose("port", "node" + n.lower(), "8080")
            check(address.startswith("127.0.0.1:"), "unexpected published interface")
            self.urls[n] = "http://" + address
        eventually(
            lambda: all(self.call(n, "/health")["node_id"] == n for n in "ABC"), "startup"
        )

    def phase(self, value: str) -> None:
        temp = self.public / "next"
        temp.write_text(value)
        temp.replace(self.public / "phase")
        eventually(lambda: all(self.call(n, "/lab")["phase"] == value for n in "ABC"), value)

    def observe(
        self, label: str, available: list[int], reserved: list[int], transit: int = 0
    ) -> None:
        balances = [self.call(n, "/v1/node")["balance"] for n in "ABC"]
        check([b["node_id"] for b in balances] == list("ABC"), "identity")
        check([b["available"] for b in balances] == available, "availability")
        check([b["reserved"] for b in balances] == reserved, "reservation totals")
        check(all(b["consumed"] == 0 for b in balances), "unexpected consumption")
        # Sample only at barriers. Count a prepare at its sender and an import
        # at its destination, regardless of how far replication has progressed.
        views = {n: self.call(n, "/v1/journal/replay")["projection"] for n in "ABC"}
        pending = sum(
            t["amount"]
            for n, p in views.items()
            for t in p["prepared"]
            if t["sender"] == n and t["transfer_id"] not in views[t["destination"]]["accepted"]
        )
        check(pending == transit, "unexpected transit")
        check(sum(available) + sum(reserved) + pending == 12, "conservation")
        sample = dict(stage=label, balances=balances, transit=pending)
        self.samples.append(sample)
        print(json.dumps(sample), flush=True)

    def exercise(self) -> None:
        self.compose("up", "-d")
        self.connect()
        self.phase("isolated")
        remaining = [4, 4, 4]
        held = [0, 0, 0]
        self.observe("initial", remaining, held)
        for i, n in enumerate("ABC"):
            for j in range(3 if n == "B" else 4):
                body = dict(resource_id="seat", amount=1, idempotency_key=f"hold{j}")
                self.call(n, "/v1/reservations", body)
                held[i] += 1
                remaining[i] -= 1
                self.observe(f"{n}{j + 1}", remaining, held)
            if n == "A":
                self.reject("A")
        for n in "ABC":
            seq = self.call(n, "/v1/journal/replay")["projection"]["sequences"]
            check(all(seq[p] == 0 for p in "ABC" if p != n), "partition bypass")
        self.phase("hold")
        request = dict(resource_id="seat", destination="A", amount=1, idempotency_key="spare")
        tid = self.call("B", "/v1/transfers", request, 202)["transfer_id"]
        path = "/v1/transfers/" + tid
        self.observe("certificate held", [0, 0, 0], held, 1)
        self.phase("duplicate")
        eventually(lambda: self.call("B", "/lab")["dropped"] >= 2, "duplicate delivery")
        check(self.call("B", path)["state"] == "pending_ack", "receipt leaked")
        self.reject("B")
        self.observe("duplicate accepted, receipts lost", [1, 0, 0], held)
        dropped = self.call("B", "/lab")["dropped"]
        self.compose("kill", "-s", "SIGKILL", "nodea", "nodeb")
        exits = {}
        for service in ("nodea", "nodeb"):
            stopped = json.loads(
                self.compose("ps", "-a", "--format", "json", service).splitlines()[0]
            )
            exits[service] = stopped["ExitCode"]
            check(exits[service] == 137, f"missing kill {service}")
        (self.public / "phase").write_text("healthy")
        self.compose("start", "nodea", "nodeb")
        self.connect()
        eventually(lambda: self.call("B", path)["state"] == "acknowledged", "retry")
        check(
            self.call("B", "/v1/transfers", request, 202)["transfer_id"] == tid,
            "retry identity",
        )
        eventually(lambda: self.converged(tid), "signed projection convergence")
        self.observe("recovered and converged", [1, 0, 0], held)
        output = dict(
            project=self.project,
            mode="docker",
            transfer_id=tid,
            samples=self.samples,
            exits=exits,
            dropped_receipts_observed=dropped,
            projection=self.call("A", "/v1/journal/replay")["projection"],
        )
        (self.folder / "result.json").write_text(json.dumps(output, indent=2))
        print(self.folder / "result.json")

    def reject(self, n: str) -> None:
        body = dict(resource_id="seat", amount=1, idempotency_key="overspend")
        check(
            self.call(n, "/v1/reservations", body, 409)["detail"] == "insufficient_rights",
            "wrong rejection",
        )

    def converged(self, tid: str) -> bool:
        reports = [self.call(n, "/v1/journal/replay") for n in "ABC"]
        p = reports[0]["projection"]
        return bool(
            tid in p["acknowledged"]
            and tid in p["accepted"]
            and p["in_transit"] == 0
            and len(p["reservations"]) == 11
            and all(
                r["projection"] == p
                and not r["waiting"]
                and not r["local_mismatches"]
                and not r["quarantined"]
                for r in reports
            )
        )


def main() -> None:
    cluster = Cluster()
    try:
        cluster.exercise()
    except Exception:
        print(cluster.compose("logs", "--tail", "15"), flush=True)
        raise
    finally:
        cluster.client.close()
        cluster.compose("down", "--volumes")
        for node in "ABC":
            (cluster.folder / "keys" / f"{node}.key").unlink()
        (cluster.public / "token").unlink()


if __name__ == "__main__":
    main()
