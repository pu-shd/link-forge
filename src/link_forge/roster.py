"""Where the list of people comes from.

Two sources, neither of which persists anything: a proxied call to
``ticket-reconciler``, or a CSV a staff member pastes in. A pasted roster lives
for the duration of the request and is never written to disk.
"""

from __future__ import annotations

import csv
import io
import logging

from .links import Person

logger = logging.getLogger("link_forge.roster")

#: Header spellings seen in exports from Drupal, Eventbrite and Excel.
_EMAIL_KEYS = ("email", "email_address", "e-mail", "mail")
_FIRST_KEYS = ("first_name", "first", "given_name", "givenname")
_LAST_KEYS = ("last_name", "last", "surname", "family_name", "familyname")
_NAME_KEYS = ("name", "full_name", "fullname", "registrant_name")


def _pick(row: dict[str, str], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = row.get(key)
        if value and value.strip():
            return value.strip()
    return None


def _split_name(value: str) -> tuple[str | None, str | None]:
    """``"Jones, Bob"`` and ``"Bob Jones"`` both work."""
    if "," in value:
        last, _, first = value.partition(",")
        return first.strip() or None, last.strip() or None
    parts = value.split(None, 1)
    if len(parts) == 1:
        return parts[0], None
    return parts[0], parts[1]


def parse_csv(text: str) -> list[Person]:
    """Parse a pasted CSV. Tolerates a BOM, quoted commas and "Last, First"."""
    if not text or not text.strip():
        return []

    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if not reader.fieldnames:
        return []

    normalised_fields = {
        (f or "").strip().lower().replace(" ", "_"): (f or "") for f in reader.fieldnames
    }

    people: list[Person] = []
    for raw in reader:
        row = {
            key: (raw.get(original) or "")
            for key, original in normalised_fields.items()
        }
        email = _pick(row, _EMAIL_KEYS)
        if not email:
            continue

        first = _pick(row, _FIRST_KEYS)
        last = _pick(row, _LAST_KEYS)
        if not first and not last:
            whole = _pick(row, _NAME_KEYS)
            if whole:
                first, last = _split_name(whole)

        people.append(Person(email=email, first_name=first, last_name=last))

    return people
