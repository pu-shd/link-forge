"""Link rendering.

The whole application is here: take a link template from the event profile, fill
in a person, and hand back a URL. No database.

The substance is **where the parameters go**. Fragment (``#``) parameters are
never sent to a server — not access logs, not ``Referer``, not a CDN. Query
(``?``) parameters are, and they land in the target's webserver log, in App
Service logs, and in every proxy between. So each link kind declares both its
style and its sensitivity, and combinations that leak are refused rather than
documented.
"""

from __future__ import annotations

import hashlib
import logging
import os
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

logger = logging.getLogger("link_forge.links")


class ParamStyle(StrEnum):
    FRAGMENT = "fragment"
    QUERY = "query"


class Sensitivity(StrEnum):
    LOW = "low"
    PII = "pii"
    BEARER = "bearer"


class LinkError(ValueError):
    """A link that cannot be rendered safely."""


@dataclass(frozen=True, slots=True)
class Person:
    email: str
    first_name: str | None = None
    last_name: str | None = None

    @property
    def full_name(self) -> str:
        return " ".join(p for p in (self.first_name, self.last_name) if p).strip()


@dataclass(frozen=True, slots=True)
class RenderedLink:
    kind: str
    label: str
    url: str
    sensitivity: str
    param_style: str
    #: Shown next to the link in the UI when it puts personal data in a log.
    warning: str | None = None


def _placeholders(person: Person, token: str | None) -> dict[str, str]:
    return {
        "email": person.email,
        "first_name": person.first_name or "",
        "last_name": person.last_name or "",
        "full_name": person.full_name,
        "token": token or "",
    }


def _substitute(template: str, values: dict[str, str]) -> str:
    """Fill ``{placeholder}`` slots, refusing unknown ones.

    An unknown placeholder raises rather than rendering an empty string: a
    reimbursement link that silently loses the signer's name looks fine and is
    useless, and nobody notices until finance rejects it.
    """
    try:
        return template.format(**values)
    except KeyError as exc:
        raise LinkError(
            f"Unknown placeholder {exc.args[0]!r} in {template!r}. "
            f"Available: {sorted(values)}"
        ) from exc
    except IndexError as exc:  # e.g. a stray "{}"
        raise LinkError(f"Malformed template {template!r}") from exc


def fingerprint(email: str) -> str:
    """Short, non-reversible tag for a log line."""
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()[:8]


def render(
    kind: str,
    template,
    person: Person,
    *,
    token: str | None = None,
) -> RenderedLink:
    """Render one link kind for one person."""
    style = ParamStyle(getattr(template, "param_style", "fragment"))
    sensitivity = Sensitivity(getattr(template, "sensitivity", "low"))

    if sensitivity is Sensitivity.BEARER and style is ParamStyle.FRAGMENT:
        # A fragment never reaches the server, so a bearer credential placed in
        # one cannot authenticate anything. Refusing is kinder than shipping a
        # link that silently does not work.
        raise LinkError(
            f"{kind!r} is a bearer link but uses fragment parameters, which never "
            "reach the server. Use param_style: query."
        )

    if sensitivity is Sensitivity.BEARER and not token:
        raise LinkError(f"No token available for {kind!r}.")

    values = _placeholders(person, token)

    fixed_query = dict(getattr(template, "query_params", {}) or {})
    for name, env_var in (getattr(template, "query_params_from_env", {}) or {}).items():
        value = os.getenv(env_var)
        if value:
            fixed_query[name] = value
        else:
            logger.debug("%s names %s for %s but it is unset", kind, env_var, name)

    fixed_fragment = dict(getattr(template, "fragment_params", {}) or {})
    prefill = {
        key: _substitute(tpl, values)
        for key, tpl in (getattr(template, "prefill", {}) or {}).items()
    }

    if style is ParamStyle.QUERY:
        query = {**fixed_query, **prefill}
        fragment = fixed_fragment
    else:
        query = fixed_query
        fragment = {**fixed_fragment, **prefill}

    url = _build(str(template.url), query=query, fragment=fragment)

    warning = None
    if style is ParamStyle.QUERY and sensitivity is not Sensitivity.LOW:
        warning = (
            "This link carries personal data in the query string, which the "
            "destination and any proxy will record in their logs. Send it to the "
            "person it belongs to, and nowhere else."
        )

    # Never log the URL: for a bearer kind it *is* the credential.
    logger.info("rendered kind=%s person=%s", kind, fingerprint(person.email))

    return RenderedLink(
        kind=kind,
        label=getattr(template, "label", kind),
        url=url,
        sensitivity=str(sensitivity),
        param_style=str(style),
        warning=warning,
    )


def _build(base: str, *, query: dict[str, str], fragment: dict[str, str]) -> str:
    parts = urlsplit(base)

    merged_query = parts.query
    if query:
        extra = urlencode(query, quote_via=quote)
        merged_query = f"{merged_query}&{extra}" if merged_query else extra

    merged_fragment = parts.fragment
    if fragment:
        extra = urlencode(fragment, quote_via=quote)
        merged_fragment = f"{merged_fragment}&{extra}" if merged_fragment else extra

    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, merged_query, merged_fragment)
    )


def visible_kinds(profile, *, role: str | None) -> list[str]:
    """Which link kinds apply to somebody in ``role``.

    A kind with no ``roles`` applies to everybody; one that lists roles applies
    only to those. Speaker-only links should not be offered for an attendee.
    """
    out = []
    for kind, template in (profile.links or {}).items():
        roles = list(getattr(template, "roles", []) or [])
        if not roles or (role and role in roles):
            out.append(kind)
    return sorted(out)
