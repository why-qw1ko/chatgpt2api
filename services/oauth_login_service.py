"""Codex OAuth authorization and manual callback handling for the console."""

from __future__ import annotations

import json
import secrets
import threading
import time
from dataclasses import dataclass
from urllib.parse import parse_qs, urlencode, urlsplit

from curl_cffi import CurlOpt, requests

from services.account_credentials import decode_access_token_payload
from services.openai_oauth import (
    AUTH_BASE,
    CODEX_CLIENT_ID,
    CODEX_REDIRECT_URI,
    CODEX_REFRESH_SCOPE,
    TOKEN_URL,
    oauth_error_fields,
    token_client_id,
)
from services.proxy_service import proxy_settings
from utils.pkce import generate_pkce


class OAuthLoginError(Exception):
    """A safe, actionable message for the OAuth import form."""


@dataclass
class _OAuthSession:
    verifier: str
    state: str
    expires_at: float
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
        account_key: tuple[str, str] | None = None,
        replace_session_id: str = "",
    ) -> dict[str, str]:
        verifier, challenge = generate_pkce()
        session_id = secrets.token_urlsafe(24)
        state = f"{session_id}.{secrets.token_urlsafe(24)}"
        params = {
            "client_id": CODEX_CLIENT_ID,
            "response_type": "code",
            "redirect_uri": CODEX_REDIRECT_URI,
            "scope": f"{CODEX_REFRESH_SCOPE} offline_access",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "login",
            "id_token_add_organizations": "true",
            "codex_cli_simplified_flow": "true",
        }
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
                verifier, state, now + self._SESSION_TTL_SECONDS, account_key,
            )

        return {
            "session_id": session_id,
            "authorize_url": f"{AUTH_BASE}/oauth/authorize?{urlencode(params)}",
            "expires_in": str(self._SESSION_TTL_SECONDS),
            "redirect_uri_prefix": CODEX_REDIRECT_URI,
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
    def _parse_callback(value: str) -> tuple[str, str, str]:
        raw = value.strip()
        if not raw or len(raw) > 8192 or any(char.isspace() or ord(char) < 32 for char in raw):
            raise OAuthLoginError("请输入有效的完整回调地址或授权码")

        if "://" not in raw:
            if not raw.isascii() or raw.startswith(("?", "#", "code=")):
                raise OAuthLoginError("请粘贴完整回调地址，或只粘贴授权码")
            return raw, "", ""

        try:
            callback = urlsplit(raw)
            expected = urlsplit(CODEX_REDIRECT_URI)
            if (callback.scheme, callback.netloc, callback.path) != (
                expected.scheme, expected.netloc, expected.path
            ) or callback.fragment:
                raise OAuthLoginError("请粘贴浏览器跳转到的 localhost OAuth 回调地址")
            fields = parse_qs(callback.query, keep_blank_values=True, max_num_fields=24)
        except ValueError:
            raise OAuthLoginError("OAuth 回调地址格式无效") from None

        states = fields.get("state", [])
        if len(states) != 1 or not states[0] or not states[0].isascii():
            raise OAuthLoginError("OAuth 回调缺少有效的 state，请复制完整地址")
        state = states[0]
        codes = fields.get("code", [])
        errors = fields.get("error", [])
        if errors and not codes:
            error = "已取消 OpenAI 授权" if errors == ["access_denied"] else "OpenAI 未完成授权"
            return "", state, error
        if errors or len(codes) != 1 or not codes[0].strip():
            raise OAuthLoginError("OAuth 回调必须包含一个有效的授权码")
        return codes[0], state, ""

    def finish(
        self,
        session_id: str,
        callback: str,
        *,
        group_id: str | None = None,
        account_key: tuple[str, str] | None = None,
        proxy_account: dict | None = None,
    ) -> dict[str, str]:
        code, state, callback_error = self._parse_callback(callback)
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
            if state and not secrets.compare_digest(state, session.state):
                raise OAuthLoginError("回调与当前授权链接不匹配，请使用对应页面的回调地址")
            if session.account_key != account_key:
                raise OAuthLoginError("授权目标或原凭据已变更，请重新生成授权链接")
            if account_key is not None and not state:
                raise OAuthLoginError("重新授权需要包含 state 的完整回调地址")
            if session.exchanging:
                raise OAuthLoginError("该 OAuth 回调正在处理，请等待结果")
            if callback_error:
                del self._sessions[session_id]
                raise OAuthLoginError(f"{callback_error}，请重新生成授权链接")
            session.exchanging = True

        try:
            payload = self._exchange_code(
                code, session.verifier, group_id, proxy_account=proxy_account,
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
        cls, code: str, verifier: str, group_id: str | None, *, proxy_account: dict | None = None,
    ) -> dict[str, str]:
        if proxy_account is None and group_id:
            proxy_account = {"group_id": group_id}
        kwargs = proxy_settings.build_session_kwargs(
            account=proxy_account,
            curl_options={CurlOpt.TIMEOUT_MS: cls._TOKEN_TIMEOUT_SECONDS * 1000},
        )
        try:
            with requests.Session(**kwargs) as session:
                with session.stream(
                    "POST",
                    TOKEN_URL,
                    headers={
                        "Accept": "application/json",
                        "Content-Type": "application/x-www-form-urlencoded",
                    },
                    data={
                        "client_id": CODEX_CLIENT_ID,
                        "code_verifier": verifier,
                        "grant_type": "authorization_code",
                        "code": code,
                        "redirect_uri": CODEX_REDIRECT_URI,
                    },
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
        except requests.RequestsError:
            raise OAuthLoginError("无法连接 OpenAI 授权服务，请检查服务端网络和代理后重试") from None

        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            data = None

        if status != 200:
            error_code, _ = oauth_error_fields(data)
            if error_code == "invalid_grant":
                raise OAuthLoginError("授权码无效、已过期或已使用，请重新生成授权链接")
            if status == 429 or status >= 500:
                raise OAuthLoginError(f"OpenAI 授权服务暂时不可用（HTTP {status}），请稍后重试")
            raise OAuthLoginError(f"OpenAI 拒绝兑换授权码（HTTP {status}）")

        if not isinstance(data, dict):
            raise OAuthLoginError("OpenAI 返回了无效的 OAuth 响应")
        tokens = {
            key: value.strip() if isinstance(value := data.get(key), str) else ""
            for key in ("access_token", "refresh_token", "id_token")
        }
        if not tokens["access_token"] or not tokens["refresh_token"]:
            raise OAuthLoginError("OpenAI 未返回完整的访问和刷新凭据，请重新授权")
        if token_client_id(tokens["access_token"], tokens["id_token"]) != CODEX_CLIENT_ID:
            raise OAuthLoginError("无法确认凭据属于 Codex OAuth 客户端，请重新授权")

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
            "source_type": "codex",
            **{key: value.strip() for key, value in metadata.items() if isinstance(value, str) and value.strip()},
        }


oauth_login_service = OAuthLoginService()
