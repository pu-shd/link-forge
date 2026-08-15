"""Speaker prefill tokens.

These are **bearer credentials**: whoever holds the URL can open and edit that
speaker's webform submission. Nine live ones leaked through a saved HTML page
during the predecessor event, which is why they are loaded from a secret at
startup and never written to a page, a log, or a repository.
"""

from __future__ import annotations

import json
import logging

logger = logging.getLogger("link_forge.tokens")


class TokenStore:
    """An in-memory ``email -> token`` map, loaded once from configuration."""

    def __init__(self, raw: str | None) -> None:
        self._by_email: dict[str, str] = {}
        if not raw:
            logger.info("no speaker tokens configured; bearer links unavailable")
            return
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            # Do not include the value in the message — it is the credential.
            logger.error("SPEAKER_LINK_TOKENS is not valid JSON; ignoring it")
            return
        if not isinstance(data, dict):
            logger.error("SPEAKER_LINK_TOKENS must be a JSON object of email -> token")
            return
        self._by_email = {
            str(k).strip().lower(): str(v) for k, v in data.items() if k and v
        }
        logger.info("loaded %d speaker token(s)", len(self._by_email))

    def get(self, email: str | None) -> str | None:
        if not email:
            return None
        return self._by_email.get(email.strip().lower())

    def __len__(self) -> int:
        return len(self._by_email)

    def __repr__(self) -> str:  # pragma: no cover - never leak the map
        return f"<TokenStore {len(self._by_email)} token(s)>"
