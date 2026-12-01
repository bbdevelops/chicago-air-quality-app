"""Development server: python -m dash_app  (env: PORT=8050, HOST=127.0.0.1, DASH_DEBUG=1)."""

from __future__ import annotations

import os

from dash_app.app import app

if __name__ == "__main__":
    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8050")),
        debug=os.environ.get("DASH_DEBUG", "1") == "1",
    )
