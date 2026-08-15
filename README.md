# link-forge

Prefilled per-person links: travel reimbursement, the DocuSign media-release
PowerForm, slide upload, and tokenised speaker webform prefill.

One of five applications in the [event-management stack](https://github.com/pu-shd/eventkit).

## Stateless by design

No database, no migrations, no backups. Everything it serves is the event
profile's `links` section templated with a name and an email.

That is also why it is its own application rather than a page inside
`ticket-reconciler`:

- the audience is event and finance staff, who should not hold an authorization
  that also exposes payment amounts and gross revenue;
- **it outlives the reconciler.** Reimbursement links get used for weeks after the
  event, when the reconciler has been torn down;
- with no schema, bolting it onto a migration-bearing application would tax that
  application forever.

## Fragment versus query — the whole point

`#`-fragment parameters are **never sent to a server**: not access logs, not
`Referer`, not a CDN. `?`-query parameters **are**, and they land in the
destination's webserver log, in App Service logs, and in every proxy between.

So each link kind declares both, and the rules are enforced rather than documented:

| Combination | Behaviour |
| --- | --- |
| `bearer` + `fragment` | **Refused.** A fragment never reaches the server, so a credential in one cannot authenticate anything. Refusing beats shipping a link that silently does nothing. |
| `bearer` with no token | **Omitted**, with a log line. |
| `query` + `pii` | Rendered with a visible warning that it will be recorded in logs. |
| `fragment` + `pii` | Fine. This is where reimbursement details belong. |

Nothing logs a rendered URL — for a bearer kind, the URL *is* the credential. Log
lines carry the kind and an eight-character hash of the address.

## Speaker tokens are bearer credentials

`SPEAKER_LINK_TOKENS` is a JSON object of `{email: token}`, loaded once at startup
and held in memory. Whoever holds one of these URLs can open and edit that speaker's
submission.

Nine live ones leaked through a saved HTML page during the predecessor event. Prefer
a Key Vault reference over a literal app setting, and regenerate them in Drupal after
every event.

## Where the people come from

Either a proxied call to `ticket-reconciler` (`ROSTER_URL`), or a CSV a staff member
pastes in. A pasted roster lives for the duration of the request and is never
written to disk.

The parser tolerates what real exports look like: a BOM, `Email Address` headers,
quoted commas, and `"Lovelace, Ada"`.

## Quickstart

```sh
docker-compose run --rm test     # the whole suite, same command as CI
docker-compose up app            # http://localhost:8000
```

## Configuration

| Setting | Default | Notes |
| --- | --- | --- |
| `AUTHORIZED_PRINCIPALS` | `""` | **Empty means deny all.** |
| `SPEAKER_LINK_TOKENS` | unset | JSON `{email: token}`. Bearer credentials. |
| `DOCUSIGN_MEDIA_RELEASE_FORM_ID` | unset | Injected into the PowerForm link. |
| `ROSTER_URL` / `ROSTER_TOKEN` | unset | Optional roster source; without it, paste a CSV. |
| `EVENT_PROFILE` | unset | Supplies every link kind. |

There is deliberately no `DATABASE_URL`, no `DRUPAL_WEBHOOK_TOKEN` and no
`ENABLE_RESTORE`: this application stores nothing and subscribes to nothing.

## Adding a link kind

Add it to `links` in the event profile. No code change:

```yaml
links:
  media_release:
    label: "Media release (DocuSign PowerForm)"
    url: "https://na3.docusign.net/Member/PowerFormSigning.aspx"
    param_style: query
    sensitivity: pii
    query_params_from_env: { PowerFormId: DOCUSIGN_MEDIA_RELEASE_FORM_ID }
    prefill:
      Signer_UserName: "{full_name}"
      Signer_Email: "{email}"
    roles: [Speaker]      # omit to offer it to everybody
```

Available placeholders: `{email}`, `{first_name}`, `{last_name}`, `{full_name}`,
`{token}`. An unknown one raises at render rather than producing an empty value —
a reimbursement link that silently loses the signer's name looks fine and is
useless.

## Deploying

```zsh
eventkit azure deploy --event my-event-2027 --dry-run   # every az command, none run
eventkit azure deploy --event my-event-2027
```

`deploy/app.conf` declares what the toolkit needs: the settings to prompt for,
generate or compute, and the manual gates this application requires. For
link-forge, every route is behind Easy Auth, and there is no database to back up.

The toolkit is idempotent and resumable — it joins the event's existing resource
group, plan and registry, or creates them if this is the event's first
application. It is the **only** writer of application settings; do not also set
them in a workflow. Full documentation:
[`docs/azure/`](https://github.com/pu-shd/eventkit/blob/main/docs/azure/README.md).

CI/CD templates for deploy, test, backup, drift, admin tasks and teardown ship
with eventkit:

```zsh
cp "$(python -c 'import eventkit.azure as a; print(a.templates_path())')"/workflows/deploy.yml \
   .github/workflows/
```

Without Azure, the container runs anywhere:

```sh
docker build --target runtime -t link-forge .
docker run -p 8000:8000 \
  -e AUTHORIZED_PRINCIPALS="you@example.edu" \
  link-forge
```

## Licence

MIT. Copyright (c) 2026 The Trustees of Princeton University.
