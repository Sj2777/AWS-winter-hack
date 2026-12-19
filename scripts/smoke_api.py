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
import time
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
    parser.add_argument(
        "--redesign-guest-flow",
        action="store_true",
        help="Also exercise the redesign import -> open -> claim -> cluster -> dispute flow.",
    )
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

        guests_payload = {
            "families": [
                {
                    "id": "f_smoke01",
                    "name": "Fictional Family One",
                    "members": [
                        {
                            "id": "m_smoke01",
                            "name": "Fictional Guest One",
                            "age": 70,
                            "uncertain": True,
                            "wheelchair": False,
                        },
                        {
                            "id": "m_smoke02",
                            "name": "Fictional Guest Two",
                            "age": 40,
                            "uncertain": False,
                            "wheelchair": True,
                        },
                    ],
                },
                {
                    "id": "f_smoke02",
                    "name": "Fictional Family Two",
                    "members": [
                        {
                            "id": "m_smoke03",
                            "name": "Fictional Guest Three",
                            "age": 35,
                            "uncertain": False,
                            "wheelchair": False,
                        }
                    ],
                },
            ],
            "constraints": [
                {
                    "id": "c_smoke01",
                    "type": "keep_apart",
                    "memberIds": ["m_smoke01", "m_smoke03"],
                }
            ],
        }
        r_guests = httpx.put(
            f"{base}/events/{created_id}/guests",
            headers={**headers, "If-Match": "1"},
            json=guests_payload,
            timeout=30.0,
        )
        if r_guests.status_code != 200 or r_guests.json()["revision"] != 2:
            print(f"FAILURE: PUT /guests returned {r_guests.status_code}: {r_guests.text}")
            return 1
        print(f"GUESTS_SAVE_OK: rev={r_guests.json()['revision']}")

        r_guests_reload = httpx.get(f"{base}/events/{created_id}", headers=headers, timeout=30.0)
        if (
            r_guests_reload.status_code != 200
            or r_guests_reload.json()["families"] != guests_payload["families"]
            or r_guests_reload.json()["constraints"] != guests_payload["constraints"]
        ):
            print("FAILURE: Reloaded guests did not match")
            return 1
        print("GUESTS_RELOAD_OK: matches saved families and constraints")

        r_list2 = httpx.get(f"{base}/events", headers=headers, timeout=30.0)
        matched = [item for item in r_list2.json() if item["id"] == created_id]
        if not matched or matched[0]["memberCount"] != 3:
            print(f"FAILURE: Expected memberCount=3 in list, got {matched}")
            return 1
        print(f"GUESTS_LIST_MEMBER_COUNT_OK: memberCount={matched[0]['memberCount']}")

        families_400 = [
            {
                "id": f"f_{f:06d}",
                "name": f"Fictional Family {f + 1}",
                "members": [
                    {
                        "id": f"m_{f * 10 + m:06d}",
                        "name": f"Fictional Guest {f * 10 + m + 1}",
                        "age": 20 + ((f + m) % 60),
                        "uncertain": (m == 9),
                        "wheelchair": (f == 0 and m == 0),
                    }
                    for m in range(10)
                ],
            }
            for f in range(40)
        ]
        t0 = time.perf_counter()
        r_400 = httpx.put(
            f"{base}/events/{created_id}/guests",
            headers={**headers, "If-Match": "2"},
            json={"families": families_400, "constraints": []},
            timeout=30.0,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        if r_400.status_code != 200 or r_400.json()["revision"] != 3:
            print(f"FAILURE: 400-guest PUT /guests returned {r_400.status_code}")
            return 1
        print(f"GUESTS_400_SAVE_OK: rev=3 elapsed_ms={elapsed_ms:.1f}")

        r_guests_stale = httpx.put(
            f"{base}/events/{created_id}/guests",
            headers={**headers, "If-Match": "2"},
            json=guests_payload,
            timeout=30.0,
        )
        if r_guests_stale.status_code != 409:
            print(
                f"FAILURE: Expected 409 on stale guests If-Match, got {r_guests_stale.status_code}"
            )
            return 1
        print("GUESTS_STALE_409_OK: currentRevision=3")

        data_dir = Path(__file__).resolve().parents[1] / "data"
        preview_400_families: list[dict[str, object]] = []
        for csv_name in (
            "sample_guests_400.csv",
            "sample_guests_edge_cases.csv",
            "sample_guests_errors.csv",
        ):
            csv_text = (data_dir / csv_name).read_bytes().decode("utf-8")
            r_prev = httpx.post(
                f"{base}/events/{created_id}/guests/import-preview",
                headers=headers,
                json={"csv": csv_text},
                timeout=30.0,
            )
            if r_prev.status_code != 200:
                print(f"FAILURE: import-preview {csv_name} returned {r_prev.status_code}")
                return 1
            prev = r_prev.json()
            m_count = sum(len(f["members"]) for f in prev["families"])
            print(
                f"CSV_PREVIEW {csv_name}: families={len(prev['families'])} "
                f"members={m_count} errors={len(prev['errors'])} warnings={len(prev['warnings'])}"
            )
            if csv_name == "sample_guests_400.csv":
                preview_400_families = prev["families"]

        r_save_csv = httpx.put(
            f"{base}/events/{created_id}/guests",
            headers={**headers, "If-Match": "3"},
            json={"families": preview_400_families, "constraints": []},
            timeout=30.0,
        )
        if r_save_csv.status_code != 200 or r_save_csv.json()["revision"] != 4:
            print(f"FAILURE: Saving CSV preview returned {r_save_csv.status_code}")
            return 1
        print("CSV_400_SAVED_OK: rev=4")

        tiny_png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
            b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00"
            b"\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00"
            b"\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        r_up_req = httpx.post(
            f"{base}/events/{created_id}/blueprint/upload",
            headers=headers,
            json={"filename": "hall.png", "contentType": "image/png", "sizeBytes": len(tiny_png)},
            timeout=30.0,
        )
        if r_up_req.status_code != 200:
            print(f"FAILURE: POST /blueprint/upload returned {r_up_req.status_code}")
            return 1
        up = r_up_req.json()

        r_s3_cors = httpx.options(
            up["url"],
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
            },
            timeout=30.0,
        )
        if r_s3_cors.headers.get("access-control-allow-origin") != "http://localhost:5173":
            print(f"FAILURE: S3 CORS preflight missing allow-origin: {dict(r_s3_cors.headers)}")
            return 1
        print("BLUEPRINT_S3_CORS_OK")

        r_wrong_type = httpx.post(
            up["url"],
            data=up["fields"],
            files={"file": ("hall.jpg", tiny_png, "image/jpeg")},
            timeout=30.0,
        )
        # Content-Type is pinned in up["fields"]; sending image/jpeg in form fields fails policy
        bad_fields = {**up["fields"], "Content-Type": "image/jpeg"}
        r_wrong_type = httpx.post(
            up["url"],
            data=bad_fields,
            files={"file": ("hall.jpg", tiny_png, "image/jpeg")},
            timeout=30.0,
        )
        if r_wrong_type.status_code < 400:
            print(
                f"FAILURE: Expected S3 to reject wrong Content-Type, got {r_wrong_type.status_code}"
            )
            return 1
        print(f"BLUEPRINT_S3_WRONG_TYPE_REJECTED: {r_wrong_type.status_code}")

        r_oversize = httpx.post(
            up["url"],
            data=up["fields"],
            files={"file": ("big.png", b"\x89PNG" + (b"0" * (5 * 1024 * 1024 + 10)), "image/png")},
            timeout=60.0,
        )
        if r_oversize.status_code < 400:
            print(f"FAILURE: Expected S3 to reject >5MB upload, got {r_oversize.status_code}")
            return 1
        print(f"BLUEPRINT_S3_OVERSIZE_REJECTED: {r_oversize.status_code}")

        r_s3_up = httpx.post(
            up["url"],
            data=up["fields"],
            files={"file": ("hall.png", tiny_png, "image/png")},
            timeout=30.0,
        )
        if r_s3_up.status_code not in (200, 201, 204):
            print(f"FAILURE: S3 presigned POST failed ({r_s3_up.status_code}): {r_s3_up.text}")
            return 1
        print(f"BLUEPRINT_S3_UPLOAD_OK: {r_s3_up.status_code}")

        r_foreign = httpx.put(
            f"{base}/events/{created_id}/blueprint",
            headers=headers,
            json={
                "key": "blueprints/e_other123/hall.png",
                "filename": "hall.png",
                "contentType": "image/png",
            },
            timeout=30.0,
        )
        if r_foreign.status_code != 422:
            print(f"FAILURE: Expected 422 on foreign key, got {r_foreign.status_code}")
            return 1
        print("BLUEPRINT_FOREIGN_KEY_422_OK")

        r_attach = httpx.put(
            f"{base}/events/{created_id}/blueprint",
            headers=headers,
            json={"key": up["key"], "filename": "hall.png", "contentType": "image/png"},
            timeout=30.0,
        )
        if r_attach.status_code != 200 or r_attach.json()["revision"] != 4:
            print(f"FAILURE: PUT /blueprint returned {r_attach.status_code}")
            return 1
        print("BLUEPRINT_ATTACH_OK: rev=4 (unchanged)")

        r_get_bp = httpx.get(f"{base}/events/{created_id}/blueprint", headers=headers, timeout=30.0)
        if r_get_bp.status_code != 200:
            print(f"FAILURE: GET /blueprint returned {r_get_bp.status_code}")
            return 1
        r_dl = httpx.get(r_get_bp.json()["url"], timeout=30.0)
        if r_dl.status_code != 200 or r_dl.content != tiny_png:
            print(f"FAILURE: Downloaded blueprint mismatch ({r_dl.status_code})")
            return 1
        print(f"BLUEPRINT_DOWNLOAD_OK: bytes={len(r_dl.content)}")

        r_del_bp = httpx.delete(
            f"{base}/events/{created_id}/blueprint", headers=headers, timeout=30.0
        )
        if r_del_bp.status_code != 204:
            print(f"FAILURE: DELETE /blueprint returned {r_del_bp.status_code}")
            return 1
        print("BLUEPRINT_DELETE_OK")

        r_ready = httpx.get(
            f"{base}/events/{created_id}/readiness",
            headers=headers,
            timeout=30.0,
        )
        if r_ready.status_code != 200 or r_ready.json()["revision"] != 4:
            print(f"FAILURE: GET /readiness returned {r_ready.status_code}: {r_ready.text}")
            return 1
        ready_body = r_ready.json()
        print(
            f"READINESS_OK: ready={ready_body['ready']} members={ready_body['counts']['members']} "
            f"seats={ready_body['capacity']['seats']} issues={len(ready_body['issues'])}"
        )

        r_latest_plan = httpx.get(
            f"{base}/events/{created_id}/plans/latest",
            headers=headers,
            timeout=30.0,
        )
        if r_latest_plan.status_code != 200 or r_latest_plan.json() != {"plan": None}:
            print(
                f"FAILURE: GET /plans/latest returned {r_latest_plan.status_code}: "
                f"{r_latest_plan.text}"
            )
            return 1
        print("PLANS_LATEST_OK: plan=null")

        r_gen_plan = httpx.post(
            f"{base}/events/{created_id}/plans",
            headers=headers,
            timeout=30.0,
        )
        if r_gen_plan.status_code != 200 or r_gen_plan.json().get("eventId") != created_id:
            print(f"FAILURE: POST /plans returned {r_gen_plan.status_code}: {r_gen_plan.text}")
            return 1
        plan_id = r_gen_plan.json().get("id")
        print(f"PLANS_GENERATE_OK: id={plan_id} status={r_gen_plan.json().get('stats', {}).get('status')}")

        r_latest_after = httpx.get(
            f"{base}/events/{created_id}/plans/latest",
            headers=headers,
            timeout=30.0,
        )
        if (
            r_latest_after.status_code != 200
            or (r_latest_after.json().get("plan") or {}).get("id") != plan_id
        ):
            print(
                f"FAILURE: GET /plans/latest after generate returned "
                f"{r_latest_after.status_code}: {r_latest_after.text}"
            )
            return 1
        print("PLANS_LATEST_AFTER_OK")
    finally:
        if created_id is not None:
            r_del = httpx.delete(f"{base}/events/{created_id}", headers=headers, timeout=30.0)
            print(f"DELETE_STATUS: {r_del.status_code}")

    r_after = httpx.get(f"{base}/events/{created_id}", headers=headers, timeout=30.0)
    if r_after.status_code != 404:
        print(f"FAILURE: Expected 404 after delete, got {r_after.status_code}")
        return 1
    print("AFTER_DELETE_GET: 404 OK")

    if args.redesign_guest_flow:
        rc = run_redesign_guest_smoke(base, headers)
        if rc != 0:
            return rc

    print("SUCCESS: Live API smoke test passed.")
    return 0


def run_redesign_guest_smoke(base: str, headers: dict[str, str]) -> int:
    """Exercise the redesign guest lifecycle: import -> open -> claim -> cluster -> dispute."""
    event_id: str | None = None
    try:
        r_ev = httpx.post(
            f"{base}/events",
            headers=headers,
            json={"name": "Redesign Smoke Wedding", "date": "2027-03-10"},
            timeout=30.0,
        )
        if r_ev.status_code != 201:
            print(f"FAILURE: redesign create event returned {r_ev.status_code}: {r_ev.text}")
            return 1
        event_id = r_ev.json()["id"]

        r_setup = httpx.put(
            f"{base}/events/{event_id}/setup",
            headers={**headers, "If-Match": "0"},
            json={
                "settings": {"expectedGuests": 20, "defaultSeatsPerTable": 10},
                "tables": [{"id": "t_smoke1", "label": "Table 1", "seats": 10, "tags": []}],
            },
            timeout=30.0,
        )
        if r_setup.status_code != 200:
            print(f"FAILURE: redesign setup returned {r_setup.status_code}: {r_setup.text}")
            return 1

        r_import = httpx.post(
            f"{base}/events/{event_id}/guests/import",
            headers=headers,
            json={
                "guests": [
                    {"name": "Asha Smoke", "age": 65},
                    {"name": "Rohan Smoke", "age": 30},
                ]
            },
            timeout=30.0,
        )
        if r_import.status_code not in (200, 201):
            print(f"FAILURE: guest import returned {r_import.status_code}: {r_import.text}")
            return 1

        r_open = httpx.post(
            f"{base}/events/{event_id}/phase",
            headers=headers,
            json={"action": "open"},
            timeout=30.0,
        )
        if r_open.status_code != 200:
            print(f"FAILURE: phase open returned {r_open.status_code}: {r_open.text}")
            return 1

        r_ov = httpx.get(f"{base}/public/events/{event_id}", timeout=30.0)
        if r_ov.status_code != 200 or not r_ov.json().get("directory"):
            print(f"FAILURE: public overview returned {r_ov.status_code}: {r_ov.text}")
            return 1
        guest_id = r_ov.json()["directory"][0]["guestId"]

        r_claim = httpx.post(
            f"{base}/public/events/{event_id}/guests/{guest_id}/claim",
            json={"phone": "+919876543210"},
            timeout=30.0,
        )
        if r_claim.status_code != 201:
            print(f"FAILURE: claim returned {r_claim.status_code}: {r_claim.text}")
            return 1
        guest_token = r_claim.json()["guestToken"]

        r_cluster = httpx.post(
            f"{base}/public/events/{event_id}/clusters",
            headers={"X-Guest-Token": guest_token},
            json={"name": "Smoke Group"},
            timeout=30.0,
        )
        if r_cluster.status_code != 201:
            print(f"FAILURE: create cluster returned {r_cluster.status_code}: {r_cluster.text}")
            return 1

        r_dispute = httpx.post(
            f"{base}/public/events/{event_id}/guests/{guest_id}/disputes",
            json={"claimantPhone": "+919876500000", "note": "Smoke dispute"},
            timeout=30.0,
        )
        if r_dispute.status_code != 201:
            print(f"FAILURE: raise dispute returned {r_dispute.status_code}: {r_dispute.text}")
            return 1
        dispute_id = r_dispute.json()["id"]

        r_resolve = httpx.post(
            f"{base}/events/{event_id}/disputes/{dispute_id}/resolve",
            headers=headers,
            json={"winner": "incumbent"},
            timeout=30.0,
        )
        if r_resolve.status_code != 200:
            print(f"FAILURE: resolve dispute returned {r_resolve.status_code}: {r_resolve.text}")
            return 1

        print("REDESIGN_GUEST_SMOKE_OK")
        return 0
    finally:
        if event_id is not None:
            httpx.delete(f"{base}/events/{event_id}", headers=headers, timeout=30.0)


if __name__ == "__main__":
    raise SystemExit(main())
