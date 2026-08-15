"""Test wiring. No database fixtures: this application is stateless."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from link_forge.app import create_app
from link_forge.deps import require_principal
from link_forge.settings import Settings

SPEAKER_TOKENS = {"ada@example.edu": "Ab3xY9zQ1mN7pL2kR8sT4vW6uJ0hG5dF"}


@pytest.fixture
def app_profile():
    """The profile this repository ships, which configures the link kinds."""
    from eventkit.eventprofile.load import load_profile

    return load_profile(Path(__file__).resolve().parents[1] / "event-profile.yaml")


@pytest.fixture
def settings() -> Settings:
    return Settings(
        authorized_principals="admin@example.edu",
        speaker_link_tokens=json.dumps(SPEAKER_TOKENS),
    )


@pytest.fixture
def app(settings: Settings, app_profile):
    return create_app(settings=settings, profile=app_profile)


@pytest.fixture
def client(app) -> Iterator[TestClient]:
    from eventkit.auth import Principal

    app.dependency_overrides[require_principal] = lambda: Principal(
        email="admin@example.edu"
    )
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def anon_client(app) -> Iterator[TestClient]:
    with TestClient(app, follow_redirects=False) as c:
        yield c
