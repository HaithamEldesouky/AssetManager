# 137 - A request with no JSON body is refused in JSON

**Type:** bug - **Depends on:** none - **Found by:** the 2026-10-19 audit, section 3.2 - **Issue:** [#314](https://github.com/HaithamEldesouky/AssetManager/issues/314)

## Finding

Nine routes answer a request with no JSON body with Flask's `415 Unsupported
Media Type` HTML page: `POST /admin/verify`, `POST /auth/verify`,
`POST /reject/<id>`, `POST /clients/checkin`, `POST /clients/push_cert`,
`POST /admin/change_password`, `GET /admin/server_config`, `POST /admin/mail` and
`POST /admin/notify_rules`. Every other route, `GET /clients` among them, answers a
missing credential with a JSON refusal. The cause is reading `request.json`, which
raises on a non-JSON content type, where the rest read
`request.get_json(silent=True)`.

Real clients always send JSON, so nothing in the field breaks today. It matters
for the next client and for anybody reading the API with curl: an HTML body is
the one refusal that has no `code`.

## Scope

- In each of the nine routes, read the body with
  `request.get_json(silent=True) or {}`, so a bodiless request reaches the route's
  own refusal (its credential check, or its missing-field check) and answers in
  JSON with a `code`.
- Find any other `request.json` reads in `server.py` and the `server_*` modules
  and change them the same way; name them in the commit.
- No change to what a well-formed request gets.

## Coverage

Server check (`api` or `doors` group): each of the nine routes, called with no
body and no content type, answers JSON with a `code` and a 4xx that is not 415.

## Cascade

- `docs/reference/api.md`: if it states a 415 anywhere, remove it. 139 edits the
  `/admin/verify` and `/auth/verify` rows after this ticket.

## Verification

- `ast.parse()` every edited Python file.
- Against a running server: `curl -X POST .../admin/verify` with no body answers
  JSON.
- `py -3.12 tools/gate.py` passes.

## Done when

No route answers a request with an HTML error page.
