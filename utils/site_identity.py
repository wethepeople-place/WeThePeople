"""Public brand shared by API documentation and user-facing templates."""

import os

PUBLIC_APP_NAME = os.getenv("WTP_PUBLIC_APP_NAME", "").strip() or "WeThePeople"
PUBLIC_APP_MARK = {"PoliticsGram": "PG"}.get(PUBLIC_APP_NAME, "WTP")
