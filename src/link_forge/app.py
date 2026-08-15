"""Application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from eventkit.auth import AllowList, DeniedTheme, EasyAuth
from eventkit.auth import install as install_auth
from eventkit.eventprofile import EventProfile
from eventkit.eventprofile.load import load_profile
from eventkit.logging import configure_logging
from eventkit.ui import static_path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .deps import AppDeps, WebhookCounters
from .routers import links
from .settings import Settings, get_settings
from .tokens import TokenStore

logger = logging.getLogger("link_forge")




def build_deps(
    *,
    settings: Settings | None = None,
    profile: EventProfile | None = None,
) -> AppDeps:
    settings = settings or get_settings()
    profile = profile or load_profile(settings.event_profile)
    profile.validate_for_app("link-forge", require=["event", "branding", "lodging"])

    auth = EasyAuth(
        AllowList.parse(settings.authorized_principals),
        dev_principal=settings.dev_principal,
        page_paths=("/",),
        theme=DeniedTheme.from_profile(profile),
    )
    tokens = TokenStore(
        settings.speaker_link_tokens.get_secret_value()
        if settings.speaker_link_tokens
        else None
    )

    return AppDeps(
        settings=settings,
        database=None,
        profile=profile,
        auth=auth,
        tokens=tokens,
        field_map=None,
        counters=WebhookCounters(),
    )


def create_app(
    *,
    settings: Settings | None = None,
    profile: EventProfile | None = None,
) -> FastAPI:
    configure_logging()
    app_deps = build_deps(settings=settings, profile=profile)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # Nothing to migrate and nothing to seed: this application has no database.
        logger.info(
            "link-forge ready event=%s kinds=%d tokens=%d",
            app_deps.profile.event.slug,
            len(app_deps.profile.links or {}),
            len(app_deps.tokens),
        )
        yield

    app = FastAPI(
        title="link-forge",
        version="1.0.0",
        summary="Prefilled per-person links. Stateless.",
        lifespan=lifespan,
    )
    app.state.deps = app_deps
    app.state.auth = app_deps.auth
    app.state.profile = app_deps.profile

    install_auth(app, app_deps.auth)

    app.include_router(links.router)

    app.mount("/ui", StaticFiles(directory=static_path()), name="ui")

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app
