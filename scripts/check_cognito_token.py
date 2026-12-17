#!/usr/bin/env python3
"""End-to-end Cognito PKCE + backend JWT verification check.

Starts a temporary callback server on http://localhost:5173/auth/callback,
opens the Cognito Managed Login page in the browser, exchanges the auth code
for tokens in memory, verifies the access token using the backend's
CognitoJwtVerifier, and prints only success/failure and sub.
Never prints or saves tokens.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import secrets
import sys
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.auth.jwt import CognitoJwtVerifier  # noqa: E402
from app.errors import UnauthorizedError  # noqa: E402

REDIRECT_URI = "http://localhost:5173/auth/callback"
SCOPES = "openid email profile"


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


def acquire_access_token(domain: str, client_id: str) -> str:
    """Run Cognito PKCE browser login on localhost:5173 and return the access token."""
    clean_domain = domain.strip().removeprefix("https://").rstrip("/")
    state = secrets.token_urlsafe(24)
    code_verifier, code_challenge = _pkce_pair()
    result: dict[str, str] = {}

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/auth/callback":
                self.send_response(404)
                self.end_headers()
                return

            params = urllib.parse.parse_qs(parsed.query)
            if "error" in params:
                result["error"] = params["error"][0]
            elif params.get("state", [None])[0] != state:
                result["error"] = "state_mismatch"
            elif "code" in params:
                result["code"] = params["code"][0]
            else:
                result["error"] = "missing_code"

            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<html><body><h3>Sign-in received. You can close this tab.</h3></body></html>"
            )

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    auth_query = urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": REDIRECT_URI,
            "scope": SCOPES,
            "state": state,
            "code_challenge_method": "S256",
            "code_challenge": code_challenge,
        }
    )
    authorize_url = f"https://{clean_domain}/oauth2/authorize?{auth_query}"

    server = HTTPServer(("127.0.0.1", 5173), CallbackHandler)
    print(f"Opening browser for Cognito login: {authorize_url}")
    webbrowser.open(authorize_url)

    while not result:
        server.handle_request()
    server.server_close()

    if "error" in result:
        raise RuntimeError(f"OAuth callback error ({result['error']}).")

    token_body = urllib.parse.urlencode(
        {
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": result["code"],
            "redirect_uri": REDIRECT_URI,
            "code_verifier": code_verifier,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"https://{clean_domain}/oauth2/token",
        data=token_body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=10.0) as resp:
        token_payload = json.loads(resp.read().decode("utf-8"))

    access_token = token_payload.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise RuntimeError("No access_token returned.")
    return access_token


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Cognito PKCE login and JWT verifier.")
    parser.add_argument("--domain", default=os.environ.get("COGNITO_DOMAIN", ""))
    parser.add_argument("--client-id", default=os.environ.get("COGNITO_CLIENT_ID", ""))
    parser.add_argument("--issuer", default=os.environ.get("COGNITO_ISSUER", ""))
    args = parser.parse_args()

    domain = args.domain.strip().removeprefix("https://").rstrip("/")
    client_id = args.client_id.strip()
    issuer = args.issuer.strip().rstrip("/")
    if not domain or not client_id or not issuer:
        print(
            "FAILURE: --domain, --client-id, and --issuer (or env vars) are required.",
            file=sys.stderr,
        )
        return 2

    try:
        access_token = acquire_access_token(domain, client_id)
    except Exception as exc:
        print(f"FAILURE: {exc}")
        return 1

    verifier = CognitoJwtVerifier(issuer=issuer, client_id=client_id)
    try:
        sub = verifier.verify_access_token(access_token)
    except UnauthorizedError:
        print("FAILURE: Backend JWT verifier rejected the access token.")
        return 1

    print(f"SUCCESS: Verified Cognito access token for sub={sub}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
