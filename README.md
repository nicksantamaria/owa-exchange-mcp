<!-- mcp-name: io.github.nhype/owa-exchange-mcp -->

# OWA Exchange MCP Server

MCP (Model Context Protocol) server for any Microsoft Exchange / OWA (Outlook Web Access) deployment. Gives LLM agents access to email, calendar, directory search, folders, availability, and meeting analytics via 29 tools.

Works with any on-premise or hosted Exchange server that exposes OWA.

## Quick Start

```bash
# Install the MCP server with browser login support
pip install -e ".[auth]"
playwright install chromium

# Sign in interactively (opens Chromium to your OWA URL for SSO/MFA)
export EXCHANGE_OWA_URL=https://owa.example.com
exchange-mcp-login          # or: python3 login.py
```

## Install

Add to your MCP client config. Replace `https://owa.example.com` with your OWA URL.

**Claude Desktop** (`~/Library/Application Support/Claude/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "exchange": {
      "command": "uvx",
      "args": ["exchange-mcp-server"],
      "env": {
        "EXCHANGE_OWA_URL": "https://owa.example.com"
      }
    }
  }
}
```

**Cursor** (`.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "exchange": {
      "command": "uvx",
      "args": ["exchange-mcp-server"],
      "env": {
        "EXCHANGE_OWA_URL": "https://owa.example.com"
      }
    }
  }
}
```

**Claude Code** (`.mcp.json`):

```json
{
  "mcpServers": {
    "exchange": {
      "command": "uvx",
      "args": ["exchange-mcp-server"],
      "env": {
        "EXCHANGE_OWA_URL": "https://owa.example.com"
      }
    }
  }
}
```

## Configuration

| Variable | Required | Description |
|---|---|---|
| `EXCHANGE_OWA_URL` | Yes | Base URL of your OWA instance |
| `EXCHANGE_COOKIE_FILE` | No | Path to session cookies file (default: `session-cookies.txt`) |

## Login

Run the interactive login CLI from a terminal:

```bash
export EXCHANGE_OWA_URL=https://owa.example.com
exchange-mcp-login
# or from a checkout:
python3 login.py
```

Optional flags:

- `--owa-url URL` — Base OWA URL (defaults to `EXCHANGE_OWA_URL`)
- `--cookie-file PATH` — Where to save session cookies (defaults to `EXCHANGE_COOKIE_FILE` or `session-cookies.txt`)
- `--timeout SECONDS` — Maximum time to wait for sign-in (default: `300`)

How it works:
1. Opens a visible Chromium browser window to `{EXCHANGE_OWA_URL}/owa/`
2. You complete your corporate SSO / MFA flow interactively (works with Entra ID, Okta, Ping, ADFS, passkeys, number-matching MFA, TOTP, SMS, etc.)
3. Waits until the browser lands back on the OWA host with an active `X-OWA-CANARY` cookie
4. Saves only the OWA-origin session cookies to `session-cookies.txt` with `0600` permissions

When your session expires, re-run `exchange-mcp-login` (or `python3 login.py`) in a terminal — the running MCP server automatically reloads the refreshed cookie file on the next request.

## Tools (29)

### Email (10)
| Tool | Description |
|---|---|
| `get_emails` | List emails from a folder with filtering |
| `get_email` | Get full email content by ID |
| `send_email` | Send a new email |
| `reply_email` | Reply to an email |
| `forward_email` | Forward an email |
| `delete_email` | Delete an email |
| `move_email` | Move email to another folder |
| `mark_email_read` | Mark email as read/unread |
| `download_attachments` | Download file attachments from an email |
| `get_email_links` | Extract hyperlinks from an email body |

### Calendar (7)
| Tool | Description |
|---|---|
| `get_calendar_events` | Get events in a date range (supports recurring expansion) |
| `create_meeting` | Create a meeting with attendees |
| `update_meeting` | Update an existing meeting |
| `cancel_meeting` | Cancel a meeting and notify attendees |
| `respond_to_meeting` | Accept, decline, or tentatively accept |
| `download_event_attachments` | Download file attachments from a calendar event |
| `get_event_links` | Extract hyperlinks from an event description |

### Directory (1)
| Tool | Description |
|---|---|
| `find_person` | Search people in Active Directory |

### Folders (7)
| Tool | Description |
|---|---|
| `get_folders` | List mail folders with unread counts |
| `create_folder` | Create a new mail folder |
| `rename_folder` | Rename an existing folder |
| `empty_folder` | Empty all items from a folder |
| `delete_folder` | Delete a mail folder |
| `move_folder` | Move a folder to a different parent |
| `check_session` | Check if the OWA session is authenticated |

### Availability (2)
| Tool | Description |
|---|---|
| `find_free_time` | Find free slots in your calendar |
| `find_meeting_time` | Find common free slots for multiple people |

### Analytics (2)
| Tool | Description |
|---|---|
| `get_meeting_stats` | Meeting count statistics for multiple people |
| `get_meeting_contacts` | Connection matrix — who you meet with most |

## Files

```
login.py                  # Thin CLI wrapper for interactive browser login
exchange_mcp/
  server.py               # FastMCP server entry point
  owa_client.py           # OWA HTTP client
  login_cli.py            # Interactive headed-browser Playwright login CLI
  tools/
    email.py              # Email tools
    calendar.py           # Calendar tools
    people.py             # Directory search
    folders.py            # Folder management & session check
    availability.py       # Free time / meeting time
    analytics.py          # Meeting stats & contacts
pyproject.toml            # Package config
```

## Security

- Corporate passwords are never stored on disk and never passed through the LLM
- Authentication happens directly in a local Chromium window against your identity provider
- Only cookies scoped to your OWA origin are saved (IdP/SSO cookies from other domains are excluded)
- Session cookie file is written with `0600` (owner read/write only) permissions
- Session cookies are only transmitted to your configured OWA server
