#!/usr/bin/env python3
"""Interactive browser login for Exchange OWA.

Thin wrapper around ``exchange_mcp.login_cli:main`` so ``python3 login.py``
continues to work alongside the installed ``exchange-mcp-login`` command.
"""

from exchange_mcp.login_cli import main

if __name__ == "__main__":
    main()
