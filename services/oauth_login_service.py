"""Browser OAuth authorization and manual callback handling for the console."""

from __future__ import annotations

import json
import secrets
import threading
import time
import uuid
from dataclasses import dataclass
from urllib.parse import parse_qs, urlencode, urlsplit

from curl_cffi import CurlOpt, requests

from services.account_credentials import decode_access_token_payload
from services.openai_oauth import (
    AUTH_BASE,
    CODEX_CLIENT_ID,
    CODEX_REDIRECT_URI,
    CODEX_REFRESH_SCOPE,
    PLATFORM_CLIENT_ID,
    PLATFORM_REDIRECT_URI,
    PLATFORM_TOKEN_URL,
    TOKEN_URL,
    OAuthLoginMethod,
    oauth_error_fields,
    token_client_id,
)
from services.proxy_service import ProxyReferenceUnavailableError, proxy_settings
from utils.pkce import generate_pkce


class OAuthLoginError(Exception):
    """A safe, actionable message for the OAuth import form."""


@dataclass(frozen=True)
class _OAuthClient:
    label: str
    client_id: str
    authorize_url: str
    token_url: str
    redirect_uri: str
    source_type: str
    json_exchange: bool = False


_CLIENTS: dict[OAuthLoginMethod, _OAuthClient] = {
    "codex": _OAuthClient(
        label="Codex",
        client_id=CODEX_CLIENT_ID,
        authorize_url=f"{AUTH_BASE}/oauth/authorize",
        token_url=TOKEN_URL,
        redirect_uri=CODEX_REDIRECT_URI,
        source_type="codex",
    ),
    "platform": _OAuthClient(
        label="Platform",
        client_id=PLATFORM_CLIENT_ID,
        authorize_url=f"{AUTH_BASE}/api/accounts/authorize",
        token_url=PLATFORM_TOKEN_URL,
        redirect_uri=PLATFORM_REDIRECT_URI,
        source_type="web",
        json_exchange=True,
    ),
}
_CALLBACK_URIS = frozenset(client.redirect_uri for client in _CLIENTS.values())
_PLATFORM_AUTH0_CLIENT = "eyJuYW1lIjoiYXV0aDAtc3BhLWpzIiwidmVyc2lvbiI6IjEuMjEuMCJ9"


@dataclass
class _OAuthSession:
    verifier: str
    state: str
    expires_at: float
    client: _OAuthClient
    account_key: tuple[str, str] | None = None
    exchanging: bool = False


class OAuthLoginService:
    """Owns pending PKCE sessions and exchanges each callback at most once at a time."""

    _SESSION_TTL_SECONDS = 10 * 60
    _MAX_SESSIONS = 64
    _TOKEN_TIMEOUT_SECONDS = 30
    _MAX_TOKEN_RESPONSE_BYTES = 64 * 1024

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, _OAuthSession] = {}

    def _purge_expired_locked(self, now: float) -> None:
        for session_id, session in list(self._sessions.items()):
            if session.expires_at <= now and not session.exchanging:
                del self._sessions[session_id]

    def start(
        self,
        email_hint: str = "",
        *,
        method: OAuthLoginMethod = "codex",
        account_key: tuple[str, str] | None = None,
        replace_session_id: str = "",
    ) -> dict[str, str]:
        client = _CLIENTS.get(method)
        if client is None:
            raise OAuthLoginError("未知的 OAuth 授权方式")
        if account_key is not None and method != "codex":
            raise OAuthLoginError("重新授权已有 Codex 账号时请选择 Codex 授权")

        verifier, challenge = generate_pkce()
        session_id = secrets.token_urlsafe(24)
        state = f"{session_id}.{secrets.token_urlsafe(24)}"
        params = {
            "client_id": client.client_id,
            "response_type": "code",
            "redirect_uri": client.redirect_uri,
            "scope": f"{CODEX_REFRESH_SCOPE} offline_access",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        if method == "platform":
            params.update({
                "issuer": AUTH_BASE,
                "audience": "https://api.openai.com/v1",
                "device_id": str(uuid.uuid4()),
                "response_mode": "query",
                "nonce": secrets.token_urlsafe(32),
                "screen_hint": "login_or_signup",
                "auth0Client": _PLATFORM_AUTH0_CLIENT,
            })
        else:
            params.update({
                "prompt": "login",
                "id_token_add_organizations": "true",
                "codex_cli_simplified_flow": "true",
            })
        if email_hint := email_hint.strip():
            params["login_hint"] = email_hint

        with self._lock:
            now = time.monotonic()
            self._purge_expired_locked(now)
            previous = self._sessions.get(replace_session_id)
            if previous is not None:
                previous_id = previous.account_key[0] if previous.account_key else ""
                account_id = account_key[0] if account_key else ""
                if previous_id != account_id:
                    raise OAuthLoginError("上一条授权链接属于不同的账号")
                if previous.exchanging:
                    raise OAuthLoginError("上一条授权正在处理，请等待结果")
                del self._sessions[replace_session_id]

            if len(self._sessions) >= self._MAX_SESSIONS:
                oldest = next((sid for sid, item in self._sessions.items() if not item.exchanging), None)
                if oldest is None:
                    raise OAuthLoginError("OAuth 导入请求过多，请稍后重试")
                del self._sessions[oldest]
            self._sessions[session_id] = _OAuthSession(
                verifier, state, now + self._SESSION_TTL_SECONDS, client, account_key,
            )

        return {
            "session_id": session_id,
            "method": method,
            "authorize_url": f"{client.authorize_url}?{urlencode(params)}",
            "expires_in": str(self._SESSION_TTL_SECONDS),
            "redirect_uri_prefix": client.redirect_uri,
        }

    def cancel(self, session_id: str) -> bool:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return False
            if session.exchanging:
                raise OAuthLoginError("该 OAuth 回调正在处理，请等待结果")
            del self._sessions[session_id]
            return True

    @staticmethod
    def _parse_callback(value: str) -> tuple[str, str, str, str]:
        raw = value.strip()
        if not raw or len(raw) > 8192 or any(char.isspace() or ord(char) < 32 for char in raw):
            raise OAuthLoginError("请输入有效的完整回调地址或授权码")

        redirect_uri = ""
        try:
            if "://" in raw:
                callback = urlsplit(raw)
                redirect_uri = f"{callback.scheme}://{callback.netloc}{callback.path}"
                if redirect_uri not in _CALLBACK_URIS or callback.fragment:
                    raise OAuthLoginError("请粘贴本次授权返回的完整回调地址")
                query = callback.query
            elif raw.startswith(("?", "code=", "state=")):
                query = raw.removeprefix("?")
            else:
                if not raw.isascii() or raw.startswith("#"):
                    raise OAuthLoginError("请粘贴完整回调地址，或只粘贴授权码")
                return raw, "", "", ""
            fields = parse_qs(query, keep_blank_values=True, max_num_fields=24)
        except ValueError:
            raise OAuthLoginError("OAuth 回调地址格式无效") from None

        states = fields.get("state", [])
        if (redirect_uri or states) and (len(states) != 1 or not states[0] or not states[0].isascii()):
            raise OAuthLoginError("OAuth 回调缺少有效的 state，请复制完整地址")
        state = states[0] if states else ""
        codes = fields.get("code", [])
        errors = fields.get("error", [])
        if errors and not codes and state:
            error = "已取消 OpenAI 授权" if errors == ["access_denied"] else "OpenAI 未完成授权"
            return "", state, redirect_uri, error
        if errors or len(codes) != 1 or not codes[0] or not codes[0].isascii() or any(
            char.isspace() or not char.isprintable() for char in codes[0]
        ):
            raise OAuthLoginError("OAuth 回调必须包含一个有效的授权码")
        return codes[0], state, redirect_uri, ""

    def finish(
        self,
        session_id: str,
        callback: str,
        *,
        group_id: str | None = None,
        account_key: tuple[str, str] | None = None,
        proxy_account: dict | None = None,
    ) -> dict[str, str]:
        code, state, redirect_uri, callback_error = self._parse_callback(callback)
        session_id = session_id.strip()
        if state:
            state_session_id = state.partition(".")[0]
            if session_id and session_id != state_session_id:
                raise OAuthLoginError("回调与当前授权链接不匹配，请使用对应页面的回调地址")
            session_id = state_session_id
        if not session_id:
            raise OAuthLoginError("缺少 OAuth 会话，请先生成授权链接")

        with self._lock:
            now = time.monotonic()
            self._purge_expired_locked(now)
            session = self._sessions.get(session_id)
            if session is None or session.expires_at <= now:
                raise OAuthLoginError("OAuth 会话已过期或已使用，请重新生成授权链接")
            if redirect_uri and redirect_uri != session.client.redirect_uri:
                raise OAuthLoginError(f"当前会话使用 {session.client.label} 授权，请回填该入口生成的回调地址")
            if state and not secrets.compare_digest(state, session.state):
                raise OAuthLoginError("回调与当前授权链接不匹配，请使用对应页面的回调地址")
            if session.account_key != account_key:
                raise OAuthLoginError("授权目标或原凭据已变更，请重新生成授权链接")
            if account_key is not None and not redirect_uri:
                raise OAuthLoginError("重新授权需要包含 state 的完整回调地址")
            if session.exchanging:
                raise OAuthLoginError("该 OAuth 回调正在处理，请等待结果")
            if callback_error:
                del self._sessions[session_id]
                raise OAuthLoginError(f"{callback_error}，请重新生成授权链接")
            session.exchanging = True

        try:
            payload = self._exchange_code(
                code, session.verifier, group_id, client=session.client, proxy_account=proxy_account,
            )
        except BaseException:
            with self._lock:
                session.exchanging = False
            raise
        with self._lock:
            del self._sessions[session_id]
        return payload

    @classmethod
    def _exchange_code(
        cls,
        code: str,
        verifier: str,
        group_id: str | None,
        *,
        client: _OAuthClient,
        proxy_account: dict | None = None,
    ) -> dict[str, str]:
        if proxy_account is None and group_id:
            proxy_account = {"group_id": group_id}
        params = {
            "client_id": client.client_id,
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": client.redirect_uri,
        }
        headers = {"Accept": "application/json"}
        if client.json_exchange:
            headers["auth0-client"] = _PLATFORM_AUTH0_CLIENT
            request_body = {"json": params}
        else:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            request_body = {"data": params}

        try:
            kwargs = proxy_settings.build_session_kwargs(
                account=proxy_account,
                curl_options={CurlOpt.TIMEOUT_MS: cls._TOKEN_TIMEOUT_SECONDS * 1000},
            )
            with requests.Session(**kwargs) as session:
                with session.stream(
                    "POST",
                    client.token_url,
                    headers=headers,
                    **request_body,
                    timeout=cls._TOKEN_TIMEOUT_SECONDS,
                    verify=True,
                    allow_redirects=False,
                ) as response:
                    status = response.status_code
                    body = bytearray()
                    for chunk in response.iter_content():
                        if len(body) + len(chunk) > cls._MAX_TOKEN_RESPONSE_BYTES:
                            raise OAuthLoginError("OpenAI OAuth 响应超出大小限制")
                        body.extend(chunk)
        except ProxyReferenceUnavailableError:
            raise OAuthLoginError("当前账号组的代理不可用，请检查代理设置后重试") from None
        except requests.RequestsError:
            raise OAuthLoginError("无法连接 OpenAI 授权服务，请检查服务端网络和代理后重试") from None

        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            data = None

        if status != 200:
            error_code, _ = oauth_error_fields(data)
            error_code = error_code.casefold()
            if error_code == "invalid_grant":
                raise OAuthLoginError(
                    f"{client.label} 授权码无效、已过期或已使用。请从当前入口重新授权并粘贴完整回调地址"
                )
            if error_code in {"invalid_client", "unauthorized_client"}:
                raise OAuthLoginError(f"OpenAI 拒绝当前 {client.label} OAuth 客户端（HTTP {status}）")
            if status == 429 or status >= 500:
                raise OAuthLoginError(f"OpenAI 授权服务暂时不可用（HTTP {status}），请稍后重试")
            raise OAuthLoginError(f"OpenAI 拒绝兑换 {client.label} 授权码（HTTP {status}）")

        if not isinstance(data, dict):
            raise OAuthLoginError("OpenAI 返回了无效的 OAuth 响应")
        tokens = {
            key: value.strip() if isinstance(value := data.get(key), str) else ""
            for key in ("access_token", "refresh_token", "id_token")
        }
        if not tokens["access_token"] or not tokens["refresh_token"]:
            raise OAuthLoginError("OpenAI 未返回完整的访问和刷新凭据，请重新授权")
        issued_client = token_client_id(tokens["access_token"], tokens["id_token"]) or PLATFORM_CLIENT_ID
        if issued_client != client.client_id:
            raise OAuthLoginError(f"返回的凭据与 {client.label} OAuth 客户端不匹配，请重新授权")

        # Claims are metadata for the account pool. They never grant console access.
        identity = decode_access_token_payload(tokens["id_token"])
        claims = identity.get("https://api.openai.com/auth")
        claims = claims if isinstance(claims, dict) else {}
        metadata = {
            "email": identity.get("email"),
            "account_id": claims.get("chatgpt_account_id"),
            "plan_type": claims.get("chatgpt_plan_type"),
        }
        return {
            **tokens,
            "source_type": client.source_type,
            **{key: value.strip() for key, value in metadata.items() if isinstance(value, str) and value.strip()},
        }


oauth_login_service = OAuthLoginService()
