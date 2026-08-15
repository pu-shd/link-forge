"""Application settings.

Lazy by design. ``get_settings()`` is cached rather than instantiated at import,
which is what lets ``create_app()`` have no import-time side effects and lets an
app's ``conftest.py`` be empty. Both predecessor repositories ran
``settings = Settings()`` and ``Base.metadata.create_all()`` at module import, so
every test file had to set environment variables *before* importing the app.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # No database_url: this application is stateless by design. Everything it
    # serves is the event profile templated with a name and an email.

    #: Comma-separated Easy Auth principals. Empty means DENY ALL, not allow all.
    authorized_principals: str = ""

    #: Path to event-profile.yaml. None falls back to eventkit's search paths.
    event_profile: str | None = None

    #: Local development only; inert on Azure (eventkit.auth refuses the bypass
    #: when WEBSITE_SITE_NAME is set).
    allow_local_dev_admin: bool = False
    local_dev_admin_principal: str | None = None

    #: JSON object of ``{email: token}``. Bearer credentials — prefer a Key
    #: Vault reference over a literal app setting.
    speaker_link_tokens: SecretStr | None = None

    #: Optional roster source. Without it, staff paste a CSV.
    roster_url: str | None = None
    roster_token: SecretStr | None = None

    @property
    def dev_principal(self) -> str | None:
        if not self.allow_local_dev_admin:
            return None
        return self.local_dev_admin_principal


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
