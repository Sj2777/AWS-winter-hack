#!/usr/bin/env python3
"""Live API smoke test against the deployed Function URL.

Reuses the PKCE login from scripts/check_cognito_token.py, verifies unauthenticated
requests return 401, then exercises create -> list -> get -> patch -> delete,
always cleaning up the created event. Never prints or saves tokens.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import httpx

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from check_cognito_token import acquire_access_token  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Live smoke test for deployed Shaadi API.")
    parser.add_argument("--api-base-url", default=os.environ.get("API_BASE_URL", ""))
    parser.add_argument("--domain", default=os.environ.get("COGNITO_DOMAIN", ""))
    parser.add_argument("--client-id", default=os.environ.get("COGNITO_CLIENT_ID", ""))
    args = parser.parse_args()

    base = args.api_base_url.strip().rstrip("/")
    domain = args.domain.strip()
    client_id = args.client_id.strip()
    if not base or not domain or not client_id:
        print(
            "FAILURE: --api-base-url, --domain, and --client-id are required.",
            file=sys.stderr,
        )
        return 2

    # 1. Unauthenticated request must return 401
    unauth = httpx.get(f"{base}/events", timeout=30.0)
    if unauth.status_code != 401:
        print(f"FAILURE: Expected 401 without token, got {unauth.status_code}")
        return 1
    print("UNAUTH_CHECK: 401 OK")

    # 2. Sign in via Cognito PKCE
    access_token = acquire_access_token(domain, client_id)
    headers = {"Authorization": f"Bearer {access_token}"}

    created_id: str | None = None
    try:
        r_create = httpx.post(
            f"{base}/events",
            headers=headers,
            json={"name": "Live Smoke Wedding", "date": "2027-02-20"},
            timeout=30.0,
        )
        if r_create.status_code != 201:
            print(f"FAILURE: POST /events returned {r_create.status_code}: {r_create.text}")
            return 1
        created = r_create.json()
        created_id = created["id"]
        print(f"CREATE_OK: id={created_id} rev={created['revision']}")

        r_list = httpx.get(f"{base}/events", headers=headers, timeout=30.0)
        if r_list.status_code != 200 or not any(item["id"] == created_id for item in r_list.json()):
            print(f"FAILURE: GET /events did not include {created_id}")
            return 1
        print(f"LIST_OK: count={len(r_list.json())}")

        r_get = httpx.get(f"{base}/events/{created_id}", headers=headers, timeout=30.0)
        if r_get.status_code != 200 or r_get.json()["id"] != created_id:
            print(f"FAILURE: GET /events/{created_id} returned {r_get.status_code}")
            return 1
        print(f"GET_OK: name={r_get.json()['name']}")

        r_patch = httpx.patch(
            f"{base}/events/{created_id}",
            headers=headers,
            json={"name": "Live Smoke Renamed"},
            timeout=30.0,
        )
        if (
            r_patch.status_code != 200
            or r_patch.json()["name"] != "Live Smoke Renamed"
            or r_patch.json()["revision"] != 0
        ):
            print(f"FAILURE: PATCH /events/{created_id} returned {r_patch.status_code}")
            return 1
        print(f"PATCH_OK: name={r_patch.json()['name']} rev={r_patch.json()['revision']}")

        setup_payload = {
            "settings": {"expectedGuests": 40, "defaultSeatsPerTable": 10},
            "tables": [
                {
                    "id": "t_smoke01",
                    "label": "Table 1",
                    "seats": 10,
                    "tags": ["warm"],
                    "position": {"x": 0.4, "y": 0.6},
                }
            ],
        }
        r_setup = httpx.put(
            f"{base}/events/{created_id}/setup",
            headers={**headers, "If-Match": "0"},
            json=setup_payload,
            timeout=30.0,
        )
        if r_setup.status_code != 200 or r_setup.json()["revision"] != 1:
            print(f"FAILURE: PUT /setup returned {r_setup.status_code}: {r_setup.text}")
            return 1
        print(f"SETUP_SAVE_OK: rev={r_setup.json()['revision']}")

        r_reload = httpx.get(f"{base}/events/{created_id}", headers=headers, timeout=30.0)
        if (
            r_reload.status_code != 200
            or r_reload.json()["settings"] != setup_payload["settings"]
            or r_reload.json()["tables"] != setup_payload["tables"]
        ):
            print(f"FAILURE: Reloaded setup did not match ({r_reload.status_code})")
            return 1
        print("SETUP_RELOAD_OK: matches saved setup")

        r_stale = httpx.put(
            f"{base}/events/{created_id}/setup",
            headers={**headers, "If-Match": "0"},
            json=setup_payload,
            timeout=30.0,
        )
        if (
            r_stale.status_code != 409
            or r_stale.json().get("error", {}).get("details", {}).get("currentRevision") != 1
        ):
            print(f"FAILURE: Expected 409 on stale If-Match, got {r_stale.status_code}")
            return 1
        print("SETUP_STALE_409_OK: currentRevision=1")

        r_missing_if_match = httpx.put(
            f"{base}/events/{created_id}/setup",
            headers=headers,
            json=setup_payload,
            timeout=30.0,
        )
        if r_missing_if_match.status_code != 428:
            print(f"FAILURE: Expected 428 without If-Match, got {r_missing_if_match.status_code}")
            return 1
        print("SETUP_MISSING_IF_MATCH_428_OK")
    finally:
        if created_id is not None:
            r_del = httpx.delete(f"{base}/events/{created_id}", headers=headers, timeout=30.0)
            print(f"DELETE_STATUS: {r_del.status_code}")

    r_after = httpx.get(f"{base}/events/{created_id}", headers=headers, timeout=30.0)
    if r_after.status_code != 404:
        print(f"FAILURE: Expected 404 after delete, got {r_after.status_code}")
        return 1
    print("AFTER_DELETE_GET: 404 OK")
    print("SUCCESS: Live API smoke test passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
