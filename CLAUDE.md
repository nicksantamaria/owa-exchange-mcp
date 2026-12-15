# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Exchange MCP is a Model Context Protocol server for any Microsoft Exchange / OWA (Outlook Web Access) deployment. It gives LLM agents full access to email, calendar, directory, availability, and meeting analytics over the standard OWA JSON API. Works with any on-premise or hosted Exchange server that exposes OWA.

## Configuration

The server uses two environment variables:

- `EXCHANGE_OWA_URL` — Base URL of the OWA instance (e.g. `https://owa.example.com`)
- `EXCHANGE_COOKIE_FILE` — (optional) Path to session cookies file. Defaults to `session-cookies.txt` next to the package.

## Structure

- `login.py` — Thin executable wrapper calling `exchange_mcp.login_cli:main`
- `exchange_mcp/` — MCP server package (29 tools)
  - `server.py` — FastMCP server with lifespan context (tolerates missing cookies at startup)
  - `owa_client.py` — Centralized OWA HTTP client
  - `login_cli.py` — Interactive headed-browser Playwright login CLI (`exchange-mcp-login`)
  - `tools/` — Tool modules: email, calendar, people, folders, availability, analytics

## Running

```bash
export EXCHANGE_OWA_URL=https://owa.example.com

pip install -e ".[auth]"      # Install MCP server + Playwright for interactive login
playwright install chromium   # One-time Chromium download for Playwright
exchange-mcp-login            # Interactive browser login (or: python3 login.py)
exchange-mcp-server           # Run MCP server (stdio transport)
```

Dependencies: `mcp`, `requests`, `playwright` (optional `[auth]` extra for interactive login).

## Architecture

**Session-based workflow**: `exchange-mcp-login` (or `python3 login.py`) opens a headed Chromium window to `{EXCHANGE_OWA_URL}/owa/` so the user can complete any corporate SSO/MFA flow interactively. Once the browser returns to the OWA host with an `X-OWA-CANARY` cookie, only OWA-origin cookies are saved to `session-cookies.txt` with `0600` permissions. Passwords are never stored on disk or passed to the LLM. The MCP server starts even if cookies are missing, and automatically reloads `session-cookies.txt` on session expiry if the user re-runs login in a terminal.

**OWA JSON API pattern**:
1. Load cookies from `session-cookies.txt` (`name=value` per line, mode `0600`)
2. Extract `X-OWA-CANARY` token for CSRF protection
3. POST JSON to `$EXCHANGE_OWA_URL/owa/service.svc?action=<ACTION>`
4. Request bodies use EWS `__type` annotations (e.g. `"CalendarItem:#Exchange"`)
5. HTTP 401/440 = session expired → reload cookies once; if still expired, prompt user to rerun `exchange-mcp-login` / `python3 login.py`

**RequestServerVersion**: `Exchange2013` for reads, `V2017_08_18` for writes.
