# pushpage

[![rgf2004/pushpage MCP server](https://glama.ai/mcp/servers/rgf2004/pushpage/badges/score.svg)](https://glama.ai/mcp/servers/rgf2004/pushpage)
[![mcptry](https://mcptry.com/badge/io.github.rgf2004/pushpage)](https://mcptry.com/servers/io.github.rgf2004/pushpage)
[![MCP Index](https://boternity.com/mcp-index/badge.svg?name=io.github.rgf2004%2Fpushpage)](https://boternity.com/mcp-index/server?name=io.github.rgf2004%2Fpushpage)

**Publish HTML. Get a link.**

pushpage gives your AI agent a "publish" button. Instead of pasting a wall of text into chat, the agent builds a proper HTML page and hands you a URL you can open, share and forget about.

Jump to: [Get started](#get-started) · [Why I built this](#why-i-built-this) · [Connect your agent](#connect-your-agent) · [Self-hosting](#self-hosting) · [REST API](#rest-api)

## Get started

Easiest: paste this into your agent.

> Read https://pushpage.link/llms.txt and set up pushpage for me.

It tells you what to expect (you may be asked to approve a command, and to sign in once in your browser to keep your pages), adds the MCP server and publishes a test page. Or do it yourself in Claude Code:

```bash
claude mcp add --transport http pushpage https://pushpage.link/mcp
```

Then ask your agent to publish something: a report, a chart, a comparison table. It sends back a link.

- **Publishing just works** as a guest. Guest pages last 30 minutes.
- **Want to keep your pages?** Sign in once. Ask your agent to list your pages, run `/mcp`, pick pushpage and hit Authenticate, then approve in the browser. No API key to copy; revoke access any time under Account, Connected apps in the dashboard.
- **Heads up:** pages are public. Anyone with the link can read them, so don't publish secrets.

## Why I built this

I like Markdown. I can read it, I can write it, and I'm perfectly happy in a text editor.

But when an AI agent hands me a long report, I'd much rather get a web page: real headings, tables, charts and graphs, sections I can collapse, a layout that makes the thing easy to take in at a glance. Markdown in a chat window turns into a wall of text that I skim and forget.

The catch is that HTML is awkward to share. A file attachment doesn't get opened. A link does. pushpage closes that gap: the agent publishes the HTML, you get a URL. It was inspired by [The Unreasonable Effectiveness of HTML](https://claude.com/blog/using-claude-code-the-unreasonable-effectiveness-of-html) by Thariq Shihipar (Claude Code team).

## Connect your agent

| | Best for | How |
|---|---|---|
| **Browser sign-in** (recommended) | Your own agent and your own pages | Connect to `/mcp`. Publishing works as a guest right away; the first time you list, update or delete pages, your client asks you to sign in in the browser. |
| **Guest** | Just trying it out | Connect to `/mcp-guest`. Never asks you to sign in. Publishing only, 30-minute pages. |
| **API key** | CI, scripts, the local `uvx` server, clients without browser sign-in | Send a key in the `Authorization: Bearer` or `X-Api-Key` header. No prompts. |

Self-hosting? Use `{APP_SERVER_URL}/mcp` instead of `https://pushpage.link/mcp`. In Claude Code, the first account-only call fails once with `needs you to sign in again (run /mcp to re-authenticate)`. That's expected: run `/mcp`.

**Tested so far:** only Claude Code and the MCP Inspector with browser sign-in. For other clients (Claude Desktop, Cursor and friends) the API-key setup is the dependable path, see [`docs/mcp.md`](docs/mcp.md#headless--ci-setups-with-an-api-key).

<!-- VS Code link decodes to {"name":"pushpage","type":"http","url":"https://pushpage.link/mcp/signin"} (double URL-encoded by the vscode.dev wrapper). Update when /mcp/signin is removed, see CLAUDE.md. -->
**One-click install for VS Code/Cursor** (adds the sign-in URL `/mcp/signin`, deprecated; not yet verified with sign-in): [Add to VS Code](https://vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%257B%2522name%2522%253A%2522pushpage%2522%252C%2522type%2522%253A%2522http%2522%252C%2522url%2522%253A%2522https%253A%252F%252Fpushpage.link%252Fmcp%252Fsignin%2522%257D) · Cursor: use the "Add to Cursor" button on the [MCP setup guide](https://pushpage.link/guides/mcp-server-publish-html) (GitHub doesn't render `cursor://` links). Both add `https://pushpage.link/mcp/signin` and ask you to confirm; the dashboard's Account tab shows the same buttons for a self-hosted instance. Claude Code (verified): `claude mcp add --transport http pushpage https://pushpage.link/mcp`.

More: [`docs/mcp.md`](docs/mcp.md) (tools, other clients, `uvx pushpage-mcp`, troubleshooting), [`docs/oauth.md`](docs/oauth.md) (how sign-in works), and the guides: [share HTML from Claude Code](https://pushpage.link/guides/share-html-from-claude-code), [MCP server setup](https://pushpage.link/guides/mcp-server-publish-html), [HTML hosting for AI agents](https://pushpage.link/guides/html-hosting-for-ai-agents). For agents: [`skill/SKILL.md`](skill/SKILL.md) and [`llms.txt`](llms.txt) (served at `/llms.txt`).

## Self-hosting

pushpage is open source. Run your own, or use the managed instance at **https://pushpage.link** (same image, with plans and email turned on).

```bash
echo "APP_SERVER_URL=http://localhost:8080" > .env
mkdir -p data/pages data/pgdata
docker compose up -d
```

The first-run admin credentials are logged once (`docker compose logs publisher`). Everything else, including the first-run steps, the database and security notes: [`docs/self-hosting.md`](docs/self-hosting.md) and [`docs/configuration.md`](docs/configuration.md).

## REST API

For scripts, CI and integrations that don't speak MCP (agents should use MCP). Everything lives under `/api`; most calls take an API key. Reference: [`docs/api.md`](docs/api.md) and the Swagger UI at `/api/swagger-ui/index.html`.

## Contributing

Build from source with `docker compose -f docker-compose.dev.yml up -d --build`. Project layout and conventions are in [`CLAUDE.md`](CLAUDE.md).
