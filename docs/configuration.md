# Configuration

All variables are set in a `.env` file in the project root and passed to the containers via `docker-compose.yml`.

## Core Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `APP_SERVER_URL` | Full public URL of the service. Used to build the `url` field in publish responses. | `http://localhost:8080` |
| `NGINX_PORT` | Host port nginx binds to. | `8080` |
| `CLEANUP_RETENTION_DAYS` | Days to retain pages before the cleanup job removes them. | `30` |
| `CLEANUP_SCHEDULE` | Cron expression controlling how often the cleanup job runs. | `0 0 * * * *` (hourly) |
| `MAX_FILE_SIZE` | Max HTML payload the publisher accepts (app-level check). | `1MB` |
| `MAX_REQUEST_SIZE` | Servlet-level request size ceiling. Should exceed `MAX_FILE_SIZE`. | `10MB` |
| `RATE_LIMIT_USER_RPM` | Max publish requests per minute for authenticated users. Admin users are exempt. `429 Too Many Requests` is returned when exceeded. | `10` |
| `RATE_LIMIT_GUEST_RPM` | Max publish requests per minute per IP for unauthenticated (guest) requests. | `5` |
| `RATE_LIMIT_SIGNUP_RPM` | Max sign-up requests (`POST /api/auth/signup`) per minute per IP. `429 Too Many Requests` is returned when exceeded. | `5` |
| `METRICS_ENABLED` | Turns on Prometheus metrics (`/actuator/prometheus`) on a separate management port (`MANAGEMENT_PORT`, default `9090`). Off: nothing listens. The port is not proxied by nginx and not published by the compose files. See [`docs/metrics.md`](metrics.md). | `false` |
| `OAUTH_ACCESS_TOKEN_MINUTES` | Lifetime of an OAuth access token for MCP sign-in (see `docs/oauth.md`). | `60` |
| `OAUTH_REFRESH_TOKEN_DAYS` | Lifetime of an OAuth refresh token; it rotates on every use. | `30` |
| `API_KEYS_MAX_PER_USER` | Max named API keys an account can hold. | `10` |
| `PINNED_PAGES_MAX_PER_USER` | Max permanent ("pinned") pages per signed-in user when `PLANS_ENABLED` is off. Admins are exempt. With `PLANS_ENABLED` the limit comes from the plan (`tier1` 5, `tier2` 20, `tier3` 100, in `Plan.java`) and this value is ignored. Permanent pages are never cleaned up; the cap bounds how much storage they can use. Beyond it, pinning fails with `409`. | `20` |
| `TRUSTED_PROXIES` | Comma-separated IPs/CIDRs of reverse proxies, tunnels or load balancers in front of nginx. nginx takes the client IP from `REAL_IP_HEADER` only for requests from these addresses. Empty disables it. See [Running behind a proxy](#running-behind-a-proxy-or-tunnel). | _(empty)_ |
| `REAL_IP_HEADER` | Header that carries the client IP when `TRUSTED_PROXIES` is set. | `X-Forwarded-For` |

## Guest Publishing

`POST /api/pages` accepts unauthenticated requests. Guest pages are auto-expired after a short window and are never shown in any user's page listing (admins see them highlighted in the dashboard).

The expiry duration is controlled by an application property in `application.properties`:

```properties
app.guest.expiration-minutes=30
```

Change this value and rebuild to adjust how long guest pages live.

## JWT Authentication

| Variable / Property | Where | Description | Default |
|---------------------|-------|-------------|---------|
| `JWT_SECRET` | `.env` | **Required.** Secret used to sign JWTs (HS256). Must be at least 32 characters. The app fails fast at startup if this is missing or blank. See [Generating a strong secret](#generating-a-strong-secret) below. | — |
| `app.jwt.expiration-hours` | `application.properties` | How long issued JWTs remain valid. Override in `application.properties` if needed. | `24` |

### Generating a strong secret

Generate a cryptographically random 256-bit (32-byte) secret and base64-encode it:

```bash
# OpenSSL (recommended)
openssl rand -base64 32

# Python
python3 -c "import secrets, base64; print(base64.b64encode(secrets.token_bytes(32)).decode())"
```

Copy the output into your `.env`:

```
JWT_SECRET=<output from above>
```

Never use a short, predictable, or human-typed string — the secret protects all authenticated sessions.

## Security Hardening (nginx)

These protections live in `nginx/default.conf`; the only related `.env` settings are `TRUSTED_PROXIES` and `REAL_IP_HEADER` (see [Running behind a proxy](#running-behind-a-proxy-or-tunnel)).

| Protection | Behavior |
|------------|----------|
| Page sandbox | `/pages/*.html` is served with `Content-Security-Policy: sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox allow-forms allow-modals` (plus `nosniff` and `Referrer-Policy: no-referrer`). Published pages are untrusted user content on the same origin as the dashboard and API. The sandbox omits `allow-same-origin`, so a page's scripts run in an opaque origin and cannot read the dashboard's `sessionStorage` JWT or call `/api` as the viewer. Side effect: pages cannot use `localStorage`, `sessionStorage` or cookies. Never add `allow-same-origin`. `allow-popups-to-escape-sandbox` makes windows the page opens (the bar links, external links) normal unsandboxed windows, so the landing page, sign-in and password managers work in them; other published pages stay sandboxed because the header applies to each response. |
| Page bar | nginx injects a slim pushpage bar (with a dismiss button) at the top of every published page as it is served, by appending `nginx/static/pp-bar.html` after the page (`add_after_body`). It is always on. The page remains sandboxed by the same CSP, and its own `<head>` (title, Open Graph tags) and URL are unchanged. A page's own scripts can remove it or tamper with it, so reporting also works directly at `/report` and by email. The bar has a **Report** link that opens the static page `/report?page=<id>` (`nginx/report.html`) with a pre-filled `mailto:` to `abuse@pushpage.link`; there is no server-side code or storage. Forks that run their own instance should change the address in `report.html` (the `#abuse-addr` text and the two `mailto:` hrefs) and, to keep it separate from upstream changes, ship their own copy of `report.html`. |
| Not indexed | `/pages/*.html` is served with `X-Robots-Tag: noindex, nofollow`, so published pages stay out of search results and their links earn no SEO value. `robots.txt` deliberately does not disallow `/pages/`: a crawler has to fetch a page to see the header. |
| Frame blocking | All other responses carry `X-Frame-Options: DENY` and `Content-Security-Policy: frame-ancestors 'none'`, so the dashboard cannot be framed. |
| Auth rate limit | `POST /api/auth/login`, `/signup`, `/forgot-password` and `/reset-password` are limited to 10 requests/minute per client IP (burst 5) via `limit_req`; excess requests get `429`. Login/signup share one bucket and forgot/reset-password another, so failed logins never block someone from resetting their password. If nginx runs behind another proxy, tunnel or load balancer, set `TRUSTED_PROXIES` so the limit keys on the real client IP rather than the proxy's. |
| Hidden files | Any path with a dot-prefixed segment (`/.env`, `/.git/config`, `/.aws/credentials`, ...) returns `404` and is not logged, except `/.well-known`. This is defense in depth against scanners; the files are not in the image anyway. |

Serving pages from a separate domain would give stronger isolation, but the sandbox header achieves the same protection without a second domain.

### Running behind a proxy or tunnel

Behind a reverse proxy, load balancer or tunnel (for example Cloudflare Tunnel), every request reaches nginx from the proxy's address. The per-IP auth rate limit then counts all visitors together, and the publisher's per-IP guest limit sees the proxy's address. Set:

```
TRUSTED_PROXIES=10.0.0.5          # the proxy/tunnel host(s), comma-separated IPs or CIDRs
REAL_IP_HEADER=X-Forwarded-For    # default; use CF-Connecting-IP for Cloudflare
```

| Setup | `TRUSTED_PROXIES` | `REAL_IP_HEADER` |
|-------|-------------------|------------------|
| No proxy (default) | _(empty)_ | _(unused)_ |
| Generic proxy / load balancer | its IP or subnet | `X-Forwarded-For` (or `X-Real-IP`) |
| Cloudflare Tunnel (`cloudflared` on another host) | the `cloudflared` host's IP | `CF-Connecting-IP` |

nginx passes the client address to the publisher by **overwriting** `X-Forwarded-For` (and `X-Real-IP`) with `$remote_addr`, never by appending to a header the client sent, so a client cannot choose its own per-IP rate-limit bucket by sending `X-Forwarded-For`. This relies on the settings above being correct: without `TRUSTED_PROXIES` behind a proxy, all visitors count as the proxy's address.

List **only** proxies you control. The header is trusted when the request comes from one of them; if an address you do not control is listed, clients behind it can spoof their IP and dodge the rate limits. Invalid entries make the nginx container fail at startup rather than being ignored. The settings are applied by `nginx/20-realip.sh` when the container starts, so restart nginx after changing them.

## Flyway Migrations

All migrations live in a single folder, `src/main/resources/db/migration/`, and are
applied in strictly increasing version order — there's a single timeline, so new migrations should
always take the next unused version number and never reuse or fall below one already
released.

## Optional features

Both are off by default and independent of each other.

| Variable | Description | Default |
|----------|-------------|---------|
| `PLANS_ENABLED` | Subscription plans: daily publish quota and plan-based page retention (`tier1`/`tier2`/`tier3`, set by an admin). Admin and guest requests are always exempt from quota, so a self-hosted instance where you're the only (admin) user is unaffected either way. See the "Subscription plans" section of `CLAUDE.md`. | `false` |
| `EMAIL_ENABLED` | Turns on everything that sends email: the SMTP sender, mandatory sign-up email verification (users must confirm their address before they can log in), and self-service password reset by email. Needs working `EMAIL_SMTP_*` settings; see [`docs/email-verification.md`](email-verification.md) and [`docs/password-reset.md`](password-reset.md). | `false` |

Password reset also works without email (admin-issued links, `ADMIN_RECOVERY`); its settings are in [`docs/password-reset.md`](password-reset.md#configuration).

## Database Variables

pushpage uses PostgreSQL. The following variables configure the connection:

| Variable | Description | Default |
|----------|-------------|---------|
| `DB_HOST` | PostgreSQL hostname | `localhost` |
| `DB_PORT` | PostgreSQL port | `5432` |
| `DB_NAME` | Database name | `pushpage` |
| `DB_USER` | Database username | `pushpage` |
| `DB_PASSWORD` | Database password | `pushpage` |

`docker-compose.yml` starts a co-located `postgres:17-alpine` container automatically. To point at an external PostgreSQL instance instead, override `DB_HOST` (and optionally `DB_PORT`) in your `.env`.
