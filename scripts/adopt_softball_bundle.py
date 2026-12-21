"""Preserve an official hosted bundle's state in a new persistent daily store."""
import argparse
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.delivery import DeliveryStore
from common.storage import ledger_lock, save_json_atomic


def adopt(bundle, ledger, state):
    bundle, ledger, state = Path(bundle).resolve(), Path(ledger).resolve(), Path(state).resolve()
    if ledger == state or state.parent / "adoption.json" in (ledger, state):
        raise ValueError("Ledger, outbox and adoption report must be separate files")
    if ledger.exists() or state.exists():
        raise ValueError("Destination state already exists; never replace a live acquisition ledger/outbox")
    target = json.loads((bundle / "site-target.json").read_text(encoding="utf-8"))
    receipt = json.loads((bundle / "delivery-report.json").read_text(encoding="utf-8"))
    if target.get("destination") != "softball_connected" or receipt.get("status") != "delivered":
        raise ValueError("Only the official hosted delivery bundle can be adopted, not local acceptance receipts")
    endpoint = urlsplit(target["endpoint"])
    if (endpoint.scheme != "https" or not endpoint.hostname or endpoint.username or endpoint.password
            or endpoint.query or endpoint.fragment or endpoint.hostname in ("localhost", "127.0.0.1", "::1")):
        raise ValueError("Official hosted receiver must use credential-free HTTPS")
    state.parent.mkdir(parents=True, exist_ok=True)
    # SQLite backup includes committed WAL content and keeps all sequence,
    # acknowledgement and attempt rows; a plain file copy would not establish it.
    with ledger_lock(bundle / "website.sqlite3"), ledger_lock(bundle / "acquisition.json"), \
            ledger_lock(state), ledger_lock(ledger), TemporaryDirectory(dir=state.parent) as temporary:
        if ledger.exists() or state.exists():
            raise ValueError("Destination state already exists")
        staged = Path(temporary) / "website.sqlite3"
        data = json.loads((bundle / "acquisition.json").read_text(encoding="utf-8"))
        if any(e.get("sport") != "softball" for e in data["events"].values()):
            raise ValueError("Bundle contains non-softball acquisition")
        with closing(sqlite3.connect((bundle / "website.sqlite3").as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(staged)) as destination:
                source.backup(destination)
        store = DeliveryStore(staged)
        try:
            store.bind_target(target["destination"], target["endpoint"], adopt_existing_receipts=True)
            before = store.summary()
            if not data["events"] or before["softball_connected"]["delivered"] != len(data["events"]):
                raise ValueError("The copied outbox does not confirm the reported delivery")
            result = store.ingest(data)
            if result["staged"] or result["quarantined"] or store.summary() != before:
                raise ValueError("Adoption changed canonical payloads or receipts; inspect the new store before use")
        finally:
            store.close()
        staged.replace(state)
        save_json_atomic(data, ledger)
        report = {"status": "adopted", "target": target, "destinations": before,
                  "ledger": str(ledger), "state": str(state), "network_requests": 0}
        save_json_atomic(report, state.parent / "adoption.json")
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(adopt(args.bundle, args.ledger, args.state), indent=2))
