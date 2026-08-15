"""HTTP surface, CSV parsing, and that the app really has no database."""

from __future__ import annotations

import pytest

from link_forge.roster import parse_csv

PROTECTED = ["/api/link-kinds", "/api/roster"]


class TestProtection:
    @pytest.mark.parametrize("path", PROTECTED)
    def test_anonymous_is_refused(self, anon_client, path):
        assert anon_client.get(path).status_code != 200

    def test_page_redirects_anonymous(self, anon_client):
        res = anon_client.get("/")
        assert res.status_code in (302, 307)

    def test_healthz_is_open(self, anon_client):
        assert anon_client.get("/healthz").json() == {"status": "ok"}


class TestStateless:
    def test_no_database_setting_exists(self):
        """Stateless by design: nothing to migrate, nothing to back up."""
        from link_forge.settings import Settings

        assert "database_url" not in Settings.model_fields

    def test_no_backup_or_restore_routes(self, client):
        for path in ("/api/admin/db-backup", "/api/admin/db-restore"):
            assert client.get(path).status_code == 404

    def test_it_needs_no_webhook_token(self):
        from link_forge.settings import Settings

        assert "drupal_webhook_token" not in Settings.model_fields


class TestLinkKinds:
    def test_lists_what_the_profile_configures(self, client):
        kinds = {k["kind"] for k in client.get("/api/link-kinds").json()}
        assert {"reimbursement", "media_release", "slide_upload", "speaker_prefill"} <= kinds

    def test_reports_style_and_sensitivity(self, client):
        by_kind = {k["kind"]: k for k in client.get("/api/link-kinds").json()}
        assert by_kind["reimbursement"]["param_style"] == "fragment"
        assert by_kind["speaker_prefill"]["sensitivity"] == "bearer"


class TestRenderingForAPerson:
    def test_attendee_gets_the_general_links(self, client):
        out = client.post(
            "/api/links",
            json={"email": "someone@example.edu", "first_name": "Some", "last_name": "One",
                  "role": "Attendee"},
        ).json()
        kinds = {link["kind"] for link in out}
        assert "reimbursement" in kinds
        # Speaker-only kinds must not be offered to an attendee.
        assert "slide_upload" not in kinds
        assert "speaker_prefill" not in kinds

    def test_speaker_with_a_token_gets_the_bearer_link(self, client):
        out = client.post(
            "/api/links",
            json={"email": "ada@example.edu", "first_name": "Ada", "last_name": "Lovelace",
                  "role": "Speaker"},
        ).json()
        by_kind = {link["kind"]: link for link in out}
        assert "speaker_prefill" in by_kind
        assert "token=" in by_kind["speaker_prefill"]["url"]

    def test_speaker_without_a_token_omits_the_bearer_link(self, client):
        """Omitted, not returned broken: a URL that silently does nothing is worse
        than not offering one."""
        out = client.post(
            "/api/links",
            json={"email": "notoken@example.edu", "role": "Speaker"},
        ).json()
        assert "speaker_prefill" not in {link["kind"] for link in out}
        # The rest still render.
        assert "reimbursement" in {link["kind"] for link in out}

    def test_reimbursement_carries_the_person_in_the_fragment(self, client):
        out = client.post(
            "/api/links",
            json={"email": "a@example.edu", "first_name": "A", "last_name": "B"},
        ).json()
        url = next(link for link in out if link["kind"] == "reimbursement")["url"]
        assert "#" in url
        assert url.split("#", 1)[1]

    def test_a_query_pii_link_carries_a_warning(self, client):
        out = client.post(
            "/api/links", json={"email": "ada@example.edu", "role": "Speaker"}
        ).json()
        slides = next(link for link in out if link["kind"] == "slide_upload")
        assert slides["warning"] is not None


class TestCsvPaste:
    def test_first_and_last_columns(self, client):
        rows = client.post(
            "/api/roster/paste",
            json={"csv": "email,first_name,last_name\na@example.edu,Ada,Lovelace\n"},
        ).json()
        assert rows == [{"email": "a@example.edu", "first_name": "Ada",
                         "last_name": "Lovelace", "role": None}]

    def test_rejects_a_csv_with_no_email_column(self, client):
        res = client.post("/api/roster/paste", json={"csv": "name\nAda Lovelace\n"})
        assert res.status_code == 400
        assert "email" in res.json()["detail"]

    def test_single_name_column_is_split(self):
        people = parse_csv("email,name\na@example.edu,Ada Lovelace\n")
        assert (people[0].first_name, people[0].last_name) == ("Ada", "Lovelace")

    def test_last_comma_first(self):
        people = parse_csv('email,name\na@example.edu,"Lovelace, Ada"\n')
        assert (people[0].first_name, people[0].last_name) == ("Ada", "Lovelace")

    def test_tolerates_a_bom(self):
        people = parse_csv("﻿email,first_name\na@example.edu,Ada\n")
        assert people[0].email == "a@example.edu"

    def test_tolerates_header_case_and_spaces(self):
        people = parse_csv("Email Address,First Name\na@example.edu,Ada\n")
        assert people[0].first_name == "Ada"

    def test_quoted_commas_survive(self):
        people = parse_csv('email,name\na@example.edu,"Le Guin, Ursula K."\n')
        assert people[0].last_name == "Le Guin"

    def test_rows_without_an_email_are_dropped(self):
        people = parse_csv("email,first_name\n,Nobody\na@example.edu,Ada\n")
        assert len(people) == 1

    def test_empty_input(self):
        assert parse_csv("") == []
        assert parse_csv("   ") == []


class TestRosterProxy:
    def test_503_when_no_source_is_configured(self, client):
        """This app outlives the reconciler; without a source, staff paste a CSV."""
        res = client.get("/api/roster")
        assert res.status_code == 503
        assert "Paste a CSV" in res.json()["detail"]
