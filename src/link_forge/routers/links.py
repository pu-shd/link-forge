"""The whole HTTP surface: link kinds, rendering, and roster input."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import HTMLResponse

from ..deps import ProfileDep, deps, require_principal
from ..links import LinkError, Person, render, visible_kinds
from ..roster import parse_csv
from ..schemas import LinkKind, LinkOut, PasteIn, PersonIn, RosterOut
from ..templating import render_page

router = APIRouter(dependencies=[Depends(require_principal)])


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def page(profile=ProfileDep) -> HTMLResponse:
    return HTMLResponse(render_page("index.html", profile))


@router.get("/api/link-kinds", response_model=list[LinkKind])
def link_kinds(profile=ProfileDep) -> list[LinkKind]:
    return [
        LinkKind(
            kind=kind,
            label=getattr(t, "label", kind),
            sensitivity=str(getattr(t, "sensitivity", "low")),
            param_style=str(getattr(t, "param_style", "fragment")),
            roles=list(getattr(t, "roles", []) or []),
        )
        for kind, t in sorted((profile.links or {}).items())
    ]


@router.post("/api/links", response_model=list[LinkOut])
def links_for(person: PersonIn, request: Request, profile=ProfileDep) -> list[LinkOut]:
    """Every link that applies to one person.

    A kind that cannot be rendered safely — a bearer link with no token, say —
    is **omitted with a log line**, not returned broken. Handing somebody a URL
    that silently does nothing is worse than not offering it.
    """
    store = deps(request).tokens
    subject = Person(
        email=person.email,
        first_name=person.first_name,
        last_name=person.last_name,
    )

    out: list[LinkOut] = []
    for kind in visible_kinds(profile, role=person.role):
        template = profile.links[kind]
        try:
            rendered = render(kind, template, subject, token=store.get(person.email))
        except LinkError as exc:
            # Logged without the address or the token.
            import logging

            logging.getLogger("link_forge.links").info(
                "skipped kind=%s reason=%s", kind, exc.__class__.__name__
            )
            continue
        out.append(LinkOut(**asdict(rendered)))
    return out


@router.post("/api/roster/paste", response_model=list[RosterOut])
def paste_roster(payload: PasteIn) -> list[RosterOut]:
    """Parse a pasted CSV. Nothing is stored."""
    people = parse_csv(payload.csv)
    if not people:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "No rows with an email address. Expected a header row containing "
            "'email', plus either 'first_name'/'last_name' or 'name'.",
        )
    return [
        RosterOut(email=p.email, first_name=p.first_name, last_name=p.last_name)
        for p in people
    ]


@router.get("/api/roster", response_model=list[RosterOut])
async def roster(request: Request) -> list[RosterOut]:
    """Proxy the reconciler's roster, if one is configured.

    Optional on purpose: this application outlives the reconciler by weeks, and
    must keep working after it is torn down. Without a source, staff paste a CSV.
    """
    settings = deps(request).settings
    if not settings.roster_url:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "No roster source configured. Paste a CSV instead, or set ROSTER_URL.",
        )

    import httpx

    headers = {}
    if settings.roster_token:
        headers["X-Roster-Token"] = settings.roster_token.get_secret_value()

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.get(settings.roster_url, headers=headers)
            res.raise_for_status()
            rows = res.json()
    except Exception as exc:  # noqa: BLE001 - degrade to paste mode, never 500
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "Could not reach the roster source. Paste a CSV instead.",
        ) from exc

    return [
        RosterOut(
            email=r.get("email") or r.get("email_address") or "",
            first_name=r.get("first_name"),
            last_name=r.get("last_name"),
            role=r.get("attendee_status"),
        )
        for r in rows
        if (r.get("email") or r.get("email_address"))
    ]
