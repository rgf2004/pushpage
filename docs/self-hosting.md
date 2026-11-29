# Self-hosting pushpage

pushpage is open source, and you can run your own. If you'd rather not, the managed instance at **https://pushpage.link** runs this exact same image, just with the `PLANS_ENABLED` and `EMAIL_ENABLED` flags on (subscription plans, sign-up verification and password-reset emails; see [`configuration.md`](configuration.md)).

## What you need

- Docker and Docker Compose
- A `.env` file in the project root with `APP_SERVER_URL` set to the URL where the service will be reachable:

```env
APP_SERVER_URL=http://localhost:8080
```

Everything else has sensible defaults. The full list is in [`configuration.md`](configuration.md).

## Run it

```bash
mkdir -p data/pages data/pgdata
docker compose up -d
```

That pulls the pre-built images and starts everything: the publisher, nginx, PostgreSQL and the MCP server. Check it's alive with `curl http://localhost:8080/api/health`, or open the dashboard at `/dashboard` or the Swagger UI at `/api/swagger-ui/index.html`.

```bash
docker compose down      # stop
docker compose down -v   # stop and wipe all pages and metadata
```

## First run (operators)

On first run, if the database has no users, the service creates an admin account and logs its credentials **once**. Find them with `docker compose logs publisher`:

```
==============================================================
No users found — bootstrap admin created.
Email    : admin@pushpage.link
Password : <random>
API Key  : pp_abc123...
Copy these credentials now. They will NOT appear again.
==============================================================
```

Copy all three. Sign in at `/dashboard` with the email and password. The API key (named "Bootstrap key") is for you as the operator: scripts, headless setups, administering the instance. You can create more named keys any time under Account, API keys.

Try it from a script:

```bash
curl -X POST http://localhost:8080/api/pages \
  -H "X-Api-Key: pp_abc123..." \
  -H "Content-Type: application/json" \
  -d '{"html": "<html><head><title>My Report</title></head><body><h1>Hello</h1></body></html>"}'
```

You get `{ "url": "http://localhost:8080/pages/a1b2c3d4.html", "id": "a1b2c3d4", ... }` back. Open the URL: that's your page. (`POST /api/pages` also works with no key; those are guest pages that expire after 30 minutes.)

**Everyone else** signs up at `/dashboard`, then connects their agent through MCP (see [Connect your agent](../README.md#connect-your-agent)) or creates their own named API key under Account. Regular users only see their own pages. As admin you manage people on the dashboard's Users tab: promote, deactivate, or generate a one-time password-reset link.

## Good to know

- **Database:** PostgreSQL, started for you by `docker-compose.yml`. To use your own, set `DB_HOST`, `DB_NAME`, `DB_USER` and `DB_PASSWORD` in `.env` ([`configuration.md`](configuration.md#database-variables)).
- **Security:** published pages are sandboxed so they can't touch the dashboard session or call the API as a viewer. Behind a reverse proxy or tunnel, set `TRUSTED_PROXIES` (and `REAL_IP_HEADER`) so rate limits see the real client IP. The rest is in [`configuration.md`](configuration.md#security-hardening-nginx).
