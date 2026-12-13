import argparse
import base64
import json
import os
import re

import httpx
import uvicorn
from fastmcp import FastMCP
from fastmcp.server.dependencies import get_http_request

from pushpage_mcp import __version__

_url = os.environ.get("PUSHPAGE_URL", "https://pushpage.link").rstrip("/")
# Public address users should open to sign up / sign in (differs from _url when the MCP
# container talks to the publisher over an internal address).
_public_url = os.environ.get("PUSHPAGE_PUBLIC_URL", "https://pushpage.link").rstrip("/")

mcp = FastMCP(
    "pushpage",
    version=__version__,
    instructions=(
        "Publish HTML as shareable pages, update them in place, list your pages, and delete them by ID. "
        "The id returned by publish_page can be passed directly to update_page and delete_page. "
        "Publishing works with no account: without one, publish_page runs in guest mode "
        "(pages expire after 30 minutes). list_pages, update_page and delete_page need an account. "
        "On the hosted /mcp URL prefer browser sign-in and do not ask the user for an API key: the first "
        "account-only call prompts the sign-in (in Claude Code the user runs /mcp and chooses Authenticate). "
        "The local stdio server (uvx pushpage-mcp) has no browser sign-in and needs PUSHPAGE_API_KEY; "
        "an API key (X-Api-Key header) is also the alternative for headless setups and clients without "
        "browser sign-in."
    ),
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _api_key() -> str:
    """API key for the current call.

    HTTP transport: taken from the request headers (each client sends its own).
    stdio transport (no HTTP request): taken from PUSHPAGE_API_KEY, or from
    AUTHORIZATION (``Bearer <key>``), set by the client launching the process.
    """
    try:
        request = get_http_request()
    except RuntimeError:
        return _env_api_key()
    headers = dict(request.headers)
    auth = headers.get("authorization", "")
    key = auth[len("Bearer "):].strip() if auth.lower().startswith("bearer ") else ""
    return key or headers.get("x-api-key", "").strip()


def _env_api_key() -> str:
    key = os.environ.get("PUSHPAGE_API_KEY", "").strip()
    if key:
        return key
    # Env var names are case-sensitive on Linux; some launchers (e.g. Glama) pass "Authorization".
    auth = (os.environ.get("AUTHORIZATION") or os.environ.get("Authorization") or "").strip()
    return auth[len("Bearer "):].strip() if auth.lower().startswith("bearer ") else auth


def _client_ip_headers() -> dict:
    """Forward the real client IP so the publisher rate-limits per client, not per MCP container.

    nginx sets X-Real-IP from the connecting address, so it is trustworthy here. Not available
    over stdio (the caller is local), where the publisher sees this machine's own address.
    """
    try:
        request = get_http_request()
    except RuntimeError:
        return {}
    ip = request.headers.get("x-real-ip") or (request.client.host if request.client else "")
    return {"X-Real-IP": ip, "X-Forwarded-For": ip} if ip else {}


def _auth_headers(token: str) -> dict:
    """How to present a credential to the API.

    API keys (``pp_...``) go in X-Api-Key. An OAuth access token is a JWT (it contains dots) and
    goes in Authorization. Nothing at all for guests: the API treats an empty key as invalid.
    """
    if not token:
        return {}
    if token.startswith("pp_") or "." not in token:
        return {"X-Api-Key": token}
    return {"Authorization": f"Bearer {token}"}


def _client() -> httpx.Client:
    headers = {"Content-Type": "application/json", **_client_ip_headers(), **_auth_headers(_api_key())}
    return httpx.Client(base_url=_url, headers=headers, timeout=30)


_GUEST_SCOPE_KEY = "pushpage_guest_endpoint"


def _transport() -> str:
    """'stdio' (no HTTP request), 'guest' (hosted /mcp-guest) or 'http' (hosted /mcp)."""
    try:
        request = get_http_request()
    except RuntimeError:
        return "stdio"
    return "guest" if request.scope.get(_GUEST_SCOPE_KEY) else "http"


def _signup_message(reason: str) -> str:
    mode = _transport()
    if mode == "stdio":
        how = (
            "This local stdio server has no browser sign-in: for account features (permanent pages, "
            "list_pages, update_page, delete_page) create an API key in the dashboard "
            f"({_public_url}/dashboard, Account, API keys; sign up there first if needed), set it as the "
            "PUSHPAGE_API_KEY environment variable and restart the server. Or connect your agent to "
            f"{_public_url}/mcp instead, which supports browser sign-in."
        )
    elif mode == "guest":
        how = (
            "This endpoint (/mcp-guest) never asks you to sign in. To use your account, re-add the server "
            f"with {_public_url}/mcp (browser sign-in; sign up at {_public_url}/dashboard if needed), or "
            "use an API key (X-Api-Key header) created in the dashboard (Account, API keys)."
        )
    else:
        how = (
            "To use your account, ask your agent to list your pages: that first account-only call triggers "
            "the browser sign-in (in Claude Code, run /mcp and choose Authenticate). No API key to copy. "
            f"No account yet? Sign up at {_public_url}/dashboard. Headless or CI setups and clients without "
            "browser sign-in can use an API key (X-Api-Key header) instead."
        )
    return f"{reason} {how}"


_PAGE_ID = re.compile(r"[A-Za-z0-9]+")


def _invalid_id(id: str) -> dict | None:
    """Error result for an id that cannot be a page id (so it is never put into a URL path), else None."""
    if isinstance(id, str) and _PAGE_ID.fullmatch(id):
        return None
    return {"error": "Invalid page id", "detail": "Use the page id (letters and digits, for example 'a1b2c3d4'), not a URL or path."}


def _guest_sign_in_required(what: str) -> dict:
    return {
        "error": "Sign in required",
        "guest_mode": True,
        "message": _signup_message(f"{what} needs a pushpage account, and this session is in guest mode (no account credential)."),
        "signup_url": f"{_public_url}/dashboard",
    }


# ── Tools ─────────────────────────────────────────────────────────────────────

@mcp.tool(annotations={"title": "Publish HTML page", "readOnlyHint": False,
                       "destructiveHint": False, "idempotentHint": False,
                       "openWorldHint": False})
def publish_page(html: str, title: str | None = None, permanent: bool = False) -> dict:
    """Publish a self-contained HTML document as a public page and return its shareable URL.

    Use this to share rich output (reports, dashboards, prototypes) as a link instead of
    pasting it into chat. Each call creates a NEW page with a new id; it never updates an
    existing one. To change a page you already published and keep its URL, use update_page
    instead of publishing again.
    The page is served publicly at the returned URL, sandboxed (scripts run, but cannot
    access the pushpage dashboard or API), so do not include secrets.

    Works without an account credential (browser sign-in or API key) in GUEST MODE: the page is created anonymously and is deleted
    after 30 minutes. In that case the result includes guest_mode=true and a message telling
    the user how to sign in (browser sign-in on the /mcp URL, or an API key for stdio and
    headless setups) for permanent retention per plan, list_pages, update_page and delete_page.
    Always relay that message to the user.
    An invalid credential is rejected with 401; it is never silently downgraded to guest mode.

    Args:
        html: Complete HTML document (inline CSS/JS; external resources are fine).
            Maximum size is set by the service (1 MB by default).
        title: Optional display title shown in list_pages. If omitted it is taken from
            the HTML <title> tag, falling back to 'Untitled'.
        permanent: Keep the page until it is unpinned or deleted instead of expiring
            (expires_at is then null). Needs an account and counts toward a per-account limit
            (409 when reached); only use it when the user asked to keep the page. In guest mode
            nothing is published and the sign-in message is returned instead. Change it later
            with set_page_permanent.

    Returns:
        {url, id, expires_at} on success: the public URL, the page id (pass it to
        delete_page), and the ISO-8601 time the page is deleted automatically (set by the
        account's retention plan, or 30 minutes in guest mode; null for a permanent page,
        which also carries permanent=true). Guest results also carry
        guest_mode=true, message and signup_url. On failure: {error, status_code, detail},
        e.g. 401 for an invalid credential, 400 if html is empty, 413 if the HTML is too large,
        429 if the quota or rate limit is exceeded (guest results then also carry a sign-up
        message, since accounts have higher limits).
    """
    guest = not _api_key()
    if guest and permanent:
        return _guest_sign_in_required("Permanent pages")
    with _client() as client:
        payload = {"html": html}
        if title is not None:
            payload["title"] = title
        if permanent:
            payload["permanent"] = True
        r = client.post("/api/pages", json=payload)
        try:
            r.raise_for_status()
        except httpx.HTTPStatusError as e:
            result = {"error": "Failed to publish page", "status_code": e.response.status_code, "detail": e.response.text}
            if guest and e.response.status_code == 429:
                result["guest_mode"] = True
                result["message"] = _signup_message("Guest publishing is rate limited.")
                result["signup_url"] = f"{_public_url}/dashboard"
            return result
        data = r.json()
        result = {"url": data["url"], "id": data["id"], "expires_at": data.get("expires_at")}
        if data.get("permanent"):
            result["permanent"] = True
        if guest:
            result["guest_mode"] = True
            result["message"] = _signup_message(
                "Published in guest mode: this page is deleted after 30 minutes (see expires_at)."
            )
            result["signup_url"] = f"{_public_url}/dashboard"
        return result


@mcp.tool(annotations={"title": "List my pages", "readOnlyHint": True,
                       "destructiveHint": False, "idempotentHint": True,
                       "openWorldHint": False})
def list_pages() -> list[dict]:
    """List the pages of the signed-in account (browser sign-in or API key), including expiry.

    Read-only. Takes no arguments. Admin accounts see every user's pages. Needs an account (browser
    sign-in or an API key). In guest mode (no credential) it returns a one-element list with
    guest_mode=true and a message telling the user how to sign in; relay that message.

    Returns:
        A list of page objects, each with id, title, url, created_at, expires_at
        (ISO-8601; null for a permanent page) and permanent (bool). Use an id with delete_page. On failure a one-element list
        [{error, status_code, detail}], e.g. status 401 for a missing or invalid credential.
    """
    if not _api_key():
        return [_guest_sign_in_required("Listing pages")]
    with _client() as client:
        r = client.get("/api/pages")
        try:
            r.raise_for_status()
        except httpx.HTTPStatusError as e:
            return [{"error": "Failed to list pages", "status_code": e.response.status_code, "detail": e.response.text}]
        return r.json()


@mcp.tool(annotations={"title": "Update a page", "readOnlyHint": False,
                       "destructiveHint": True, "idempotentHint": True,
                       "openWorldHint": False})
def update_page(id: str, html: str, title: str | None = None, permanent: bool | None = None) -> dict:
    """Replace the HTML of one of your published pages, keeping the same id and URL.

    Use this to fix or refresh a page you already published instead of publishing a new one
    (links already shared keep working). The previous content is overwritten and cannot be
    recovered. You can only update your own pages (admin accounts can update any page), and
    the page's expiry restarts from now under the owner's retention (a permanent page stays permanent). An update counts toward
    the publish rate limit (not the daily quota). Needs an
    account (browser sign-in or an API key): in guest mode (no credential) it returns
    guest_mode=true and a message telling the user how to sign in; relay that message. Guest pages cannot
    be updated (they expire after 30 minutes); publish a new page instead.

    Args:
        id: The page id returned by publish_page or listed by list_pages (for example
            'a1b2c3d4'), not the full URL.
        html: The complete new HTML document (same format and size limit as publish_page).
        title: Optional new display title. If omitted it is taken from the HTML <title>
            tag, falling back to 'Untitled'.
        permanent: Optional. True makes the page permanent, False makes it expire again; omit
            to leave it as it is. To change only this, without re-sending the HTML, use
            set_page_permanent.

    Returns:
        {url, id, expires_at} on success (same url and id as before, with the new expiry;
        expires_at is null and permanent=true for a permanent page).
        On failure {error, status_code, detail}, e.g. 404 if the id does not exist (or was
        deleted or expired), 403 if the page is not yours or is a guest page, 400 if html is
        empty, 413 if it is too large, 429 if the rate limit is exceeded, 401 if the
        credential is invalid. A 403 caused by a missing OAuth scope carries a message telling the user to
        remove and reconnect the app.
    """
    if not _api_key():
        return _guest_sign_in_required("Updating pages")
    if (bad := _invalid_id(id)) is not None:
        return bad
    with _client() as client:
        payload = {"html": html}
        if title is not None:
            payload["title"] = title
        if permanent is not None:
            payload["permanent"] = permanent
        r = client.put(f"/api/pages/{id}", json=payload)
        try:
            r.raise_for_status()
        except httpx.HTTPStatusError as e:
            result = {"error": "Failed to update page", "status_code": e.response.status_code, "detail": e.response.text}
            if e.response.status_code == 403 and "scope" in (e.response.text or "").lower():
                result["message"] = ("This app's sign-in does not allow updating pages (it was connected before the "
                                     "update permission existed). Ask the user to remove the pushpage app under "
                                     "Account > Connected apps in the dashboard and connect it again.")
            return result
        data = r.json()
        result = {"url": data["url"], "id": data["id"], "expires_at": data.get("expires_at")}
        if data.get("permanent"):
            result["permanent"] = True
        return result


@mcp.tool(annotations={"title": "Make a page permanent or expiring", "readOnlyHint": False,
                       "destructiveHint": False, "idempotentHint": True,
                       "openWorldHint": False})
def set_page_permanent(id: str, permanent: bool) -> dict:
    """Keep one of your pages until you remove it (permanent=true), or let it expire again (false).

    A permanent page is never cleaned up automatically (expires_at becomes null). Making it
    expire again restarts the normal retention window from now, so it is then eligible for
    automatic deletion. Each account can hold a limited number of permanent pages (409 when the
    limit is reached; unpin or delete one first). Only use this when the user asked for it. You can
    only change your own pages (admin accounts can change any page). Needs an account (browser
    sign-in or an API key): in guest mode it returns guest_mode=true and a message telling the
    user how to sign in; relay that message. Guest pages cannot be made permanent.

    Args:
        id: The page id returned by publish_page or listed by list_pages, not the full URL.
        permanent: True to keep the page, False to make it expire again.

    Returns:
        {url, id, expires_at, permanent} on success. On failure {error, status_code, detail},
        e.g. 404 if the id does not exist, 403 if the page is not yours or is a guest page,
        409 if the permanent page limit is reached, 401 for an invalid credential.
    """
    if not _api_key():
        return _guest_sign_in_required("Permanent pages")
    if (bad := _invalid_id(id)) is not None:
        return bad
    with _client() as client:
        r = client.patch(f"/api/pages/{id}", json={"permanent": permanent})
        try:
            r.raise_for_status()
        except httpx.HTTPStatusError as e:
            result = {"error": "Failed to change page", "status_code": e.response.status_code, "detail": e.response.text}
            if e.response.status_code == 403 and "scope" in (e.response.text or "").lower():
                result["message"] = ("This app's sign-in does not allow changing pages. Ask the user to remove the "
                                     "pushpage app under Account > Connected apps in the dashboard and connect it again.")
            return result
        data = r.json()
        return {"url": data["url"], "id": data["id"], "expires_at": data.get("expires_at"),
                "permanent": bool(data.get("permanent"))}


@mcp.tool(annotations={"title": "Delete a page", "readOnlyHint": False,
                       "destructiveHint": True, "idempotentHint": False,
                       "openWorldHint": False})
def delete_page(id: str) -> dict:
    """Permanently delete one of your published pages, making its URL stop working.

    This cannot be undone. You can only delete your own pages (admin accounts can delete
    any page). Needs an account (browser sign-in or an
    API key): in guest mode (no credential) it returns guest_mode=true and a message telling
    the user how to sign in; relay that message. Guest pages cannot be deleted; they expire after 30 minutes.

    Args:
        id: The page id returned by publish_page or listed by list_pages (for example
            'a1b2c3d4'), not the full URL.

    Returns:
        {deleted: true, id} on success. On failure {error, status_code, detail}, e.g. 404
        if the id does not exist, 403 if the page is not yours, 401 if the credential is invalid.
    """
    if not _api_key():
        return _guest_sign_in_required("Deleting pages")
    if (bad := _invalid_id(id)) is not None:
        return bad
    with _client() as client:
        r = client.delete(f"/api/pages/{id}")
        try:
            r.raise_for_status()
        except httpx.HTTPStatusError as e:
            return {"error": "Failed to delete page", "status_code": e.response.status_code, "detail": e.response.text}
        return {"deleted": True, "id": id}


@mcp.tool(annotations={"title": "Service health", "readOnlyHint": True,
                       "destructiveHint": False, "idempotentHint": True,
                       "openWorldHint": False})
def health() -> dict:
    """Check whether the pushpage service is reachable and healthy.

    Read-only. Takes no arguments and needs no account or key.

    Returns:
        {status: 'UP'} when the service is healthy. On failure {error, status_code, detail}.
    """
    with _client() as client:
        r = client.get("/api/health")
        try:
            r.raise_for_status()
        except httpx.HTTPStatusError as e:
            return {"error": "Service unreachable", "status_code": e.response.status_code, "detail": e.response.text}
        return r.json()


# ── Gateway helpers (OAuth) ───────────────────────────────────────────────────

_GUEST_PATH = "/mcp-guest"
_CREDENTIAL_HEADERS = {"authorization", "x-api-key"}


def _bearer_or_key(headers) -> str:
    auth = headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[len("Bearer "):].strip()
    return headers.get("x-api-key", "").strip()


async def _token_is_valid(token: str) -> bool:
    """Ask the API whether this credential belongs to an active account."""
    async with httpx.AsyncClient(base_url=_url, timeout=10) as client:
        r = await client.get("/api/me", headers=_auth_headers(token))
    return r.status_code == 200


async def _send_unavailable(send) -> None:
    body = b'{"error":"unavailable","message":"pushpage could not check your sign-in right now, try again shortly"}'
    await send({"type": "http.response.start", "status": 503, "headers": [
        (b"content-type", b"application/json"),
        (b"retry-after", b"5"),
        (b"content-length", str(len(body)).encode()),
    ]})
    await send({"type": "http.response.body", "body": body})


# ── Lazy authentication on /mcp ───────────────────────────────────────────────

# Tools that need an account on /mcp, and the OAuth scope each needs. A call to one of them without
# a credential is answered with a transport-level 401 so the client shows its sign-in prompt.
# UPDATE THIS TABLE whenever a tool that needs an account is added (and the matching scope in
# OAuthScopes.java); everything not listed here is public and never challenged.
_PROTECTED_TOOL_SCOPES = {
    "list_pages": "pages:read",
    "delete_page": "pages:delete",
    "update_page": "pages:update",
    "set_page_permanent": "pages:update",
}
# Tools that are public (anonymous and API-key callers pass untouched) but need a scope when the caller
# presents an OAuth token: such a token without it gets a 403 challenge instead of an API tool error.
_TOKEN_HOLDER_TOOL_SCOPES = {"publish_page": "pages:publish"}
# Every challenge asks for the full set, so one consent covers all account tools and a client that follows
# the challenge never ends up with a token that can list pages but not publish. Keep in step with
# OAuthScopes.SUPPORTED (Java).
_ALL_ACCOUNT_SCOPES = ["pages:publish", "pages:update", "pages:read", "pages:delete"]
_MCP_PATH = "/mcp"
# POST bodies are buffered (and replayed unchanged) to read the JSON-RPC method only up to this
# many bytes. A bigger body (the publish_page HTML limit is far smaller) is passed on untouched
# and its tool calls are not inspected here; the tools still refuse guests themselves.
# nginx's default client_max_body_size (1m) on the /mcp location means such bodies normally never reach
# the gateway; the in-tool and API checks still apply for direct access to the MCP container.
_MAX_INSPECT_BYTES = 10 * 1024 * 1024


def _is_oauth_jwt(token: str) -> bool:
    return bool(token) and not token.startswith("pp_") and "." in token


def _tool_scopes(body: bytes) -> tuple[set[str], set[str]]:
    """Scopes needed by the ``tools/call`` messages in a JSON-RPC body (single or batch).

    Returns (scopes of protected tools, scopes of public tools that token holders need).
    """
    try:
        message = json.loads(body)
    except Exception:  # ValueError, or RecursionError on deeply nested JSON: pass the body on untouched
        return set(), set()
    protected: set[str] = set()
    token_only: set[str] = set()
    for item in message if isinstance(message, list) else [message]:
        if not isinstance(item, dict) or item.get("method") != "tools/call":
            continue
        params = item.get("params")
        name = params.get("name") if isinstance(params, dict) else None
        if not isinstance(name, str):
            continue
        if name in _PROTECTED_TOOL_SCOPES:
            protected.add(_PROTECTED_TOOL_SCOPES[name])
        if name in _TOKEN_HOLDER_TOOL_SCOPES:
            token_only.add(_TOKEN_HOLDER_TOOL_SCOPES[name])
    return protected, token_only


def _token_scopes(token: str) -> set[str] | None:
    """The ``scope`` claim of a JWT the API already accepted, or None when it has none.

    Read only to compare scopes; the signature is not checked here because the API did that.
    No scope claim means a dashboard session (unrestricted).
    """
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        scope = claims.get("scope")
    except Exception:
        return None
    return set(scope.split()) if isinstance(scope, str) else None


async def _send_challenge(send, status: int, error: str, description: str | None) -> None:
    parts = [f'error="{error}"']
    if description:
        parts.append(f'error_description="{description}"')
    parts.append(f'resource_metadata="{_public_url}/.well-known/oauth-protected-resource/mcp"')
    parts.append(f'scope="{" ".join(_ALL_ACCOUNT_SCOPES)}"')
    body = json.dumps({"error": error,
                       "message": description or "Authentication required"}).encode()
    await send({"type": "http.response.start", "status": status, "headers": [
        (b"content-type", b"application/json"),
        (b"www-authenticate", ("Bearer " + ", ".join(parts)).encode()),
        (b"content-length", str(len(body)).encode()),
    ]})
    await send({"type": "http.response.body", "body": body})


async def _read_body(receive) -> tuple[list[dict], bytes]:
    """Read request body messages up to the inspection cap. Returns (messages read, body bytes)."""
    messages: list[dict] = []
    body = b""
    while True:
        message = await receive()
        messages.append(message)
        if message["type"] != "http.request":  # disconnect
            return messages, body
        body += message.get("body", b"")
        if not message.get("more_body", False) or len(body) > _MAX_INSPECT_BYTES:
            return messages, body


def _replaying(messages: list[dict], receive):
    """A receive callable that hands the inner app the buffered messages, then the live stream."""
    queue = list(messages)

    async def replay():
        if queue:
            return queue.pop(0)
        return await receive()

    return replay


class SignInGateway:
    """ASGI wrapper that serves the same MCP server at more than one URL (``/mcp`` and ``/mcp-guest``).

    - ``/mcp``: lazy authentication. Anonymous callers can initialize, list tools and use the public
      tools (publish_page, health). A call to a protected tool (``_PROTECTED_TOOL_SCOPES``) without a
      credential gets a 401 with the OAuth discovery pointer, so the client prompts for sign-in and
      retries. A JWT access token is checked with the API on every POST (401 if invalid, 503 if the
      API is down, 403 insufficient_scope if it lacks a scope the call needs). API keys (``pp_``) pass
      through untouched. GET (event stream) and DELETE (end session) are never inspected.
    - ``/mcp-guest``: always a guest. Any credential sent is dropped, so the session is keyless
      whatever the client has configured.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].rstrip("/") == _GUEST_PATH:
            headers = [(k, v) for k, v in scope["headers"] if k.decode().lower() not in _CREDENTIAL_HEADERS]
            scope = dict(scope, path="/mcp", raw_path=b"/mcp", headers=headers, **{_GUEST_SCOPE_KEY: True})
        elif (scope["type"] == "http" and scope["path"].rstrip("/") == _MCP_PATH
              and scope.get("method", "").upper() == "POST"):
            receive = await self._lazy_auth(scope, receive, send)
            if receive is None:
                return
        await self.app(scope, receive, send)

    async def _lazy_auth(self, scope, receive, send):
        """Decide a POST to /mcp. Returns the receive to give the app, or None if already answered."""
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        token = _bearer_or_key(headers)
        messages, body = await _read_body(receive)
        protected, token_only = _tool_scopes(body) if len(body) <= _MAX_INSPECT_BYTES else (set(), set())
        replay = _replaying(messages, receive)

        if _is_oauth_jwt(token):
            try:
                valid = await _token_is_valid(token)
            except Exception:
                await _send_unavailable(send)
                return None
            if not valid:
                await _send_challenge(send, 401, "invalid_token", "The access token is invalid or expired")
                return None
            granted = _token_scopes(token)
            if granted is not None and not (protected | token_only) <= granted:
                await _send_challenge(send, 403, "insufficient_scope", None)
                return None
        elif protected and not token:
            await _send_challenge(send, 401, "invalid_token", "Authentication required for this tool")
            return None
        return replay


# ── Entry point ───────────────────────────────────────────────────────────────

def main(argv: list[str] | None = None, *, default_transport: str = "stdio",
         default_host: str = "127.0.0.1") -> None:
    """Run the MCP server.

    ``pushpage-mcp`` (the PyPI command) defaults to stdio for local MCP clients.
    The Docker image runs ``server.py``, which defaults to streamable-http.
    """
    parser = argparse.ArgumentParser(
        prog="pushpage-mcp",
        description="pushpage MCP server: publish, list and delete HTML pages.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--stdio", action="store_true", help="serve over stdio (local clients)")
    mode.add_argument("--http", action="store_true", help="serve streamable-http at /mcp")
    parser.add_argument("--host", default=os.environ.get("HOST", default_host),
                        help="HTTP bind address (default: %(default)s)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")),
                        help="HTTP port (default: %(default)s)")
    args = parser.parse_args(argv)

    if args.stdio:
        transport = "stdio"
    elif args.http:
        transport = "http"
    else:
        transport = os.environ.get("PUSHPAGE_MCP_TRANSPORT", default_transport).lower()

    if transport == "stdio":
        # Launched by an MCP client; the API key comes from the environment.
        mcp.run(transport="stdio")
        return
    app = SignInGateway(mcp.http_app(path="/mcp", transport="streamable-http"))
    uvicorn.run(app, host=args.host, port=args.port)


def cli() -> None:
    """Console-script entry point (``pushpage-mcp``)."""
    main()
