"""OpenAI OAuth client bindings and token response fields."""

from __future__ import annotations

from typing import Literal

from services.account_credentials import decode_access_token_payload


AUTH_BASE = "https://auth.openai.com"
TOKEN_URL = f"{AUTH_BASE}/oauth/token"
PLATFORM_TOKEN_URL = f"{AUTH_BASE}/api/accounts/oauth/token"
PLATFORM_REDIRECT_URI = "https://platform.openai.com/auth/callback"
PLATFORM_CLIENT_ID = "app_2SKx67EdpoN0G6j64rFvigXD"
CODEX_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
CODEX_REDIRECT_URI = "http://localhost:1455/auth/callback"
CODEX_REFRESH_SCOPE = "openid profile email"

OAuthLoginMethod = Literal["codex", "platform"]

_KNOWN_CLIENTS = (PLATFORM_CLIENT_ID, CODEX_CLIENT_ID)


def token_client_id(access_token: str, id_token: str = "") -> str | None:
    """Identify a known OAuth client from claims for refresh routing only."""
    access = decode_access_token_payload(access_token)
    identity = decode_access_token_payload(id_token)
    for value in (access.get("client_id"), access.get("azp"), identity.get("azp")):
        if isinstance(value, str) and value in _KNOWN_CLIENTS:
            return value

    audience = identity.get("aud")
    if isinstance(audience, str):
        return audience if audience in _KNOWN_CLIENTS else None
    if isinstance(audience, list):
        known_audiences = [client_id for client_id in _KNOWN_CLIENTS if client_id in audience]
        if len(known_audiences) == 1:
            return known_audiences[0]
    return None


def codex_credential_identity(access_token: str, id_token: str = "") -> tuple[str, str] | None:
    """Read a workspace and user pair for an existing-account credential update."""
    for token in (access_token, id_token):
        claims = decode_access_token_payload(token)
        auth = claims.get("https://api.openai.com/auth")
        if not isinstance(auth, dict):
            continue
        workspace = auth.get("chatgpt_account_id")
        user = auth.get("chatgpt_user_id") or auth.get("user_id") or claims.get("sub")
        if isinstance(workspace, str) and isinstance(user, str) and workspace.strip() and user.strip():
            return workspace.strip(), user.strip()
    return None


def oauth_error_fields(data: object) -> tuple[str, str]:
    if not isinstance(data, dict):
        return "", ""
    error = data.get("error")
    nested = error if isinstance(error, dict) else {}
    code = str(
        nested.get("code")
        or data.get("code")
        or (error if isinstance(error, str) else "")
        or ""
    ).strip()
    description = str(
        data.get("error_description")
        or nested.get("message")
        or data.get("message")
        or nested.get("description")
        or ""
    ).strip()
    return code, description
