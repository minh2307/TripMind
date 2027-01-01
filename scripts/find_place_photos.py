"""List Unsplash candidates for a place so a person can pick the right one.

The first search result is often a different place, so nothing is chosen automatically. Look at each
picture, then add the right one to apps/web/src/lib/placePhotos.ts.

    UNSPLASH_ACCESS_KEY=... python scripts/find_place_photos.py "Cau Rong Da Nang" "Chua Cau Hoi An"
    UNSPLASH_ACCESS_KEY=... python scripts/find_place_photos.py --use <photo id>   # report a chosen photo
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import httpx

API = "https://api.unsplash.com"


def access_key() -> str:
    key = os.environ.get("UNSPLASH_ACCESS_KEY", "")
    env_file = Path(__file__).resolve().parents[1] / ".env"
    if not key and env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("UNSPLASH_ACCESS_KEY="):
                key = line.split("=", 1)[1].strip()
    return key


def describe(photo: dict[str, Any]) -> str:
    place = (photo.get("location") or {}).get("name") or ""
    text = (photo.get("description") or photo.get("alt_description") or "").replace("\n", " ")
    return f"{photo['id']} | {photo['user']['name']} (@{photo['user']['username']}) | {place} | {text[:120]} | {photo['urls']['small']}"


def main(arguments: list[str]) -> int:
    key = access_key()
    if not arguments or not key:
        print(__doc__ if key else "UNSPLASH_ACCESS_KEY is not set.", file=sys.stderr)
        return 2
    with httpx.Client(base_url=API, timeout=15, headers={"Authorization": f"Client-ID {key}", "Accept-Version": "v1"}) as client:
        if arguments[0] == "--use":
            for photo_id in arguments[1:]:
                photo = client.get(f"/photos/{photo_id}").raise_for_status().json()
                # Unsplash asks for this call whenever a photo is chosen for use.
                client.get(photo["links"]["download_location"]).raise_for_status()
                print(describe(photo), "|", photo["urls"]["raw"].split("?")[0])
            return 0
        for query in arguments:
            response = client.get("/search/photos", params={
                "query": query, "per_page": 10, "orientation": "landscape", "content_filter": "high"})
            response.raise_for_status()
            print(f"## {query} (requests left this hour: {response.headers.get('X-Ratelimit-Remaining')})")
            for photo in response.json()["results"]:
                print("  ", describe(photo))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
