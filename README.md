# link-forge

Generates prefilled per-person links: reimbursement forms, media releases, slide uploads, tokenized prefills.

One of five applications in the
[event-management stack](https://github.com/pu-shd/event-stack), built on
[eventkit](https://github.com/pu-shd/eventkit).

## What it does

- Renders one link per person from templates in the event profile.
- Pulls a roster from the reconciler, or takes a pasted CSV.
- Refuses to emit a bearer link for someone with no token, rather than a broken one.
- Warns when a link puts personal data in a query string.

**Keep this one running after the event** — reimbursements arrive for weeks.

## Quickstart

```sh
docker-compose up            # http://localhost:8000
docker-compose run --rm test
```

## Routes

| Route | Auth | |
|---|---|---|
| `GET /` | user | roster and link cards |
| `GET /api/links?email=` | user | rendered links for one person |
| `GET /api/link-kinds` | user | what the profile configures |
| `POST /api/roster/paste` | user | CSV → rows, never persisted |
| `GET /healthz` | none | liveness |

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

## Stateless by design

No database, no migrations, nothing to back up. Speaker tokens are held in
memory from an environment variable or Key Vault.

## Fragment versus query

`#fragment` parameters never reach a server — not access logs, not `Referer`,
not a proxy. `?query` parameters do.

Each link kind declares `param_style` and `sensitivity`. A `bearer` kind with
`fragment` is refused; a `query` + `pii` kind renders a warning.

Logs record the link kind and a hash prefix of the email — never a rendered URL.

## Speaker tokens are bearer credentials

Whoever holds one can edit that person's submission. Never commit one, never put
one in a shared document, and rotate after the event.

## Deploying

```zsh
eventkit azure deploy --event my-event-2027 --dry-run   # prints every az command
eventkit azure deploy --event my-event-2027
```

Idempotent and resumable; it joins the event's existing resource group, plan and
registry or creates them. `deploy/app.conf` declares the settings and gates.
Every route is behind Easy Auth, and there is no database to back up.

CI/CD templates:

```zsh
TPL="$(python -c 'import eventkit.azure as a; print(a.templates_path())')"
cp "$TPL"/workflows/{deploy,test,backup}.yml .github/workflows/
```

Without Azure, the container runs anywhere:

```sh
docker build --target runtime -t link-forge .
docker run -p 8000:8000 \
  -v "$PWD/event-profile.yaml:/app/event-profile.yaml:ro" \
  -e AUTHORIZED_PRINCIPALS="you@example.edu" \
  link-forge
```

→ [Deployment guide](https://github.com/pu-shd/eventkit/blob/main/docs/azure/README.md)

## Licence

MIT. Copyright (c) 2026 The Trustees of Princeton University.
