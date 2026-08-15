"""Link rendering, and the parameter-placement rules that make it safe."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest

from link_forge.links import (
    LinkError,
    ParamStyle,
    Person,
    Sensitivity,
    fingerprint,
    render,
    visible_kinds,
)

ADA = Person(email="ada@example.edu", first_name="Ada", last_name="Lovelace")
TOKEN = "Ab3xY9zQ1mN7pL2kR8sT4vW6uJ0hG5dF"


class T:
    """A link template double, matching the profile's shape."""

    def __init__(self, **kw):
        self.url = kw.pop("url", "https://example.edu/form")
        self.label = kw.pop("label", "A form")
        self.param_style = kw.pop("param_style", "fragment")
        self.sensitivity = kw.pop("sensitivity", "low")
        self.query_params = kw.pop("query_params", {})
        self.query_params_from_env = kw.pop("query_params_from_env", {})
        self.fragment_params = kw.pop("fragment_params", {})
        self.prefill = kw.pop("prefill", {})
        self.roles = kw.pop("roles", [])


def fragment_of(url: str) -> dict:
    return parse_qs(urlsplit(url).fragment)


def query_of(url: str) -> dict:
    return parse_qs(urlsplit(url).query)


class TestPlaceholders:
    def test_substitutes_a_person(self):
        link = render("x", T(prefill={"who": "{full_name}", "mail": "{email}"}), ADA)
        frag = fragment_of(link.url)
        assert frag["who"] == ["Ada Lovelace"]
        assert frag["mail"] == ["ada@example.edu"]

    def test_url_encodes(self):
        weird = Person(email="a+b@example.edu", first_name="Ada & Co")
        link = render("x", T(prefill={"who": "{first_name}", "mail": "{email}"}), weird)
        assert "Ada & Co" not in link.url  # encoded, not raw
        assert fragment_of(link.url)["who"] == ["Ada & Co"]

    def test_unknown_placeholder_raises_rather_than_blanking(self):
        """A reimbursement link that silently loses the signer's name looks fine
        and is useless, and nobody notices until finance rejects it."""
        with pytest.raises(LinkError, match="Unknown placeholder"):
            render("x", T(prefill={"who": "{nope}"}), ADA)

    def test_missing_name_renders_empty_not_none(self):
        link = render("x", T(prefill={"who": "{first_name}"}), Person(email="a@example.edu"))
        assert "None" not in link.url


class TestParameterPlacement:
    def test_fragment_style_puts_prefill_in_the_fragment(self):
        link = render("x", T(param_style="fragment", prefill={"a": "{email}"}), ADA)
        assert query_of(link.url) == {}
        assert fragment_of(link.url)["a"] == ["ada@example.edu"]

    def test_query_style_puts_prefill_in_the_query(self):
        link = render("x", T(param_style="query", prefill={"a": "{email}"}), ADA)
        assert query_of(link.url)["a"] == ["ada@example.edu"]

    def test_fixed_fragment_params_are_kept(self):
        link = render("x", T(fragment_params={"Purpose": "EXCON 2030"}), ADA)
        assert fragment_of(link.url)["Purpose"] == ["EXCON 2030"]

    def test_env_backed_query_params(self, monkeypatch):
        monkeypatch.setenv("POWERFORM", "pf-123")
        link = render(
            "x",
            T(param_style="query", query_params_from_env={"PowerFormId": "POWERFORM"}),
            ADA,
        )
        assert query_of(link.url)["PowerFormId"] == ["pf-123"]

    def test_an_unset_env_param_is_omitted_not_empty(self, monkeypatch):
        monkeypatch.delenv("POWERFORM", raising=False)
        link = render(
            "x",
            T(param_style="query", query_params_from_env={"PowerFormId": "POWERFORM"}),
            ADA,
        )
        assert "PowerFormId" not in query_of(link.url)

    def test_existing_query_on_the_base_url_survives(self):
        link = render(
            "x",
            T(url="https://example.edu/f?r=1", param_style="query", prefill={"a": "{email}"}),
            ADA,
        )
        q = query_of(link.url)
        assert q["r"] == ["1"] and q["a"] == ["ada@example.edu"]


class TestSensitivityRules:
    def test_bearer_in_a_fragment_is_refused(self):
        """A fragment never reaches the server, so a bearer credential in one
        cannot authenticate anything. Refusing beats shipping a dead link."""
        with pytest.raises(LinkError, match="never reach the server"):
            render(
                "speaker",
                T(param_style="fragment", sensitivity="bearer", prefill={"token": "{token}"}),
                ADA,
                token=TOKEN,
            )

    def test_bearer_without_a_token_is_refused(self):
        with pytest.raises(LinkError, match="No token"):
            render(
                "speaker",
                T(param_style="query", sensitivity="bearer", prefill={"token": "{token}"}),
                ADA,
                token=None,
            )

    def test_bearer_with_a_token_renders(self):
        link = render(
            "speaker",
            T(param_style="query", sensitivity="bearer", prefill={"token": "{token}"}),
            ADA,
            token=TOKEN,
        )
        assert query_of(link.url)["token"] == [TOKEN]

    def test_query_plus_pii_warns(self):
        """These land in the destination's logs and every proxy between."""
        link = render(
            "slides", T(param_style="query", sensitivity="pii", prefill={"e": "{email}"}), ADA
        )
        assert link.warning is not None
        assert "logs" in link.warning

    def test_fragment_plus_pii_does_not_warn(self):
        link = render(
            "reimb",
            T(param_style="fragment", sensitivity="pii", prefill={"e": "{email}"}),
            ADA,
        )
        assert link.warning is None

    def test_low_sensitivity_query_does_not_warn(self):
        link = render("x", T(param_style="query", sensitivity="low"), ADA)
        assert link.warning is None


class TestLogging:
    def test_no_url_email_or_token_reaches_the_logs(self, caplog):
        """For a bearer kind the URL *is* the credential."""
        import logging

        with caplog.at_level(logging.DEBUG):
            render(
                "speaker",
                T(param_style="query", sensitivity="bearer", prefill={"token": "{token}"}),
                ADA,
                token=TOKEN,
            )
        logged = "\n".join(r.getMessage() for r in caplog.records)
        assert TOKEN not in logged
        assert "ada@example.edu" not in logged
        assert "@" not in logged

    def test_fingerprint_is_stable_and_not_reversible(self):
        assert fingerprint("Ada@Example.edu") == fingerprint("ada@example.edu")
        assert "@" not in fingerprint("ada@example.edu")


class TestVisibleKinds:
    def test_a_kind_with_no_roles_applies_to_everybody(self):
        class P:
            links = {"reimb": T()}

        assert visible_kinds(P(), role=None) == ["reimb"]

    def test_a_role_scoped_kind_is_hidden_from_others(self):
        class P:
            links = {"slides": T(roles=["Speaker"]), "reimb": T()}

        assert visible_kinds(P(), role="Attendee") == ["reimb"]
        assert set(visible_kinds(P(), role="Speaker")) == {"reimb", "slides"}


class TestEnums:
    def test_styles_and_sensitivities(self):
        assert {s.value for s in ParamStyle} == {"fragment", "query"}
        assert {s.value for s in Sensitivity} == {"low", "pii", "bearer"}
