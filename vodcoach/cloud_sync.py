"""Explicit, non-destructive download of cloud results into an offline Store."""

import argparse
import getpass
import hashlib
import json
import re
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .store import Store


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def download(url, token, store, snapshot=None):
    parts = urlsplit(url)
    if parts.scheme != "https" and not (
        parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1")
    ):
        raise ValueError("Use HTTPS or local development server")
    client = build_opener(NoRedirect)

    def fetch(path):
        request = Request(
            url.rstrip("/") + path, headers={"Authorization": "Bearer " + token}
        )
        with client.open(request, timeout=120) as response:
            if snapshot:
                raw = response.read((1 << 30) + 1)
                if len(raw) > 1 << 30 or hashlib.sha256(raw).hexdigest() != snapshot:
                    raise ValueError("Invalid snapshot")
                return json.loads(raw)
            return json.load(response)

    known = {(r["match_id"], r["steamid"]) for r in store.list_analyses()}
    if snapshot is not None:
        if not re.fullmatch("[0-9a-f]{64}", snapshot):
            raise ValueError("Invalid snapshot id")
        data = fetch("/snapshots/" + snapshot)
        if "_telemetry_file" in data:
            raise ValueError("Unexpected sidecar path")
        if (data["match_id"], data["steamid"]) in known:
            return 0
        store.save(data)
        return 1
    added = 0
    for row in fetch("/history"):
        key = row["match_id"], row["steamid"]
        if key in known:
            continue
        data = fetch("/history/" + "/".join(quote(k, safe="") for k in key))
        if (data["match_id"], data["steamid"]) != key or "_telemetry_file" in data:
            raise ValueError("Unexpected report identity")
        store.save(data)
        known.add(key)
        added += 1
    return added


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("database")
    parser.add_argument("--snapshot")
    args = parser.parse_args()
    target = Store(args.database)
    try:
        print(
            download(
                args.url, getpass.getpass("Session token: "), target, args.snapshot
            )
        )
    finally:
        target.close()
