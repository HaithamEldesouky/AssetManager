# 132 - The Lookup Sheet a fresh install serves uploads back

**Type:** bug - **Depends on:** none - **Found by:** the 2026-10-19 audit, 3.1 item 6 - **Issue:** [#309](https://github.com/HaithamEldesouky/AssetManager/issues/309) - **Needs:** six facts from the store before it can be finished (see Decision)

## Finding

On a fresh install, `GET /lookup/file` then `POST /lookup/upload` of the same
workbook answers `400 bad_rows`. `docs/reference/api.md`'s `/lookup/file` row
promises the opposite: "a client that uploads what it downloaded gets the same
assets back".

The audit read this as six embedded assets with no Serial Number. Re-derived from
`DEFAULT_LOOKUP_B64` for this ticket, the cause is one step earlier: **all 3462
rows of the embedded sheet carry a Serial Number, and six Serial Numbers appear on
two rows each.**

| Serial Number | First row (keeps it) | Second row (loses it) | Type |
|---|---|---|---|
| `553JC5J` | 6793 | 8293 | Desktop |
| `DPPMK3J` | 6920 | 6929 | Desktop |
| `9MPMM3J` | 6945 | 6954 | Desktop |
| `CN0TP223737317BJF02U` | 7359 | 7389 | Screen |
| `CN036WJX7426153O1G6L` | 9207 | 9208 | Screen |
| `C02VQ4XRG8WN` | 10024 | 10026 | Laptop |

`_seed_assets_if_empty` (`server_lookup.py` ~236-292) clears a repeated
identifier from the later row, deliberately and documented ("6 of its 3462 rows
share a Serial Number"). So the `assets` table of every install seeded from the
embedded sheet holds six assets with no Serial Number. `/lookup/file` exports them,
and `_asset_shape_error` (`register_assets.py:85-108`) refuses them on the way back
in: since 103 (#279) an asset needs both identifiers.

Two texts are wrong: `_asset_shape_error`'s docstring ("The embedded sheet already
has this shape on every one of its rows", `register_assets.py:91`) and ticket 103,
which stated the same.

## Decision

The check is right and the sheet is wrong. 103 and `CONTEXT.md` say every asset
carries both identifiers, and a Serial Number names one physical machine, so each
pair above is a data-entry error in the department's sheet. Relaxing
`_asset_shape_error` would re-open what 103 closed. What it takes:

1. **From the store (a person, hence `ready-for-human`):** for each pair, which
   Asset Number really carries that serial, and the real serial of the other one.
2. **The embedded sheet corrected** with those twelve facts and re-encoded into
   `DEFAULT_LOOKUP_B64` in `server.py` (rule 11: it stays embedded there).
3. **Installs already seeded** hold the six serial-less rows. The Admin fills each
   from Manage Assets (Edit), or the corrected sheet is uploaded through
   `POST /lookup/upload` / the Lookup Sheet window - both doors are admin-password
   only (rule 11). Write the step into the release notes for the version that
   ships this.

Until step 1 is answered, an agent can do the rest of the code: the two docstrings,
and the `bad_rows` refusal naming each refused row's Asset Number so the Admin
can find it.

## Scope

- Correct the six pairs in the embedded workbook and re-encode
  `DEFAULT_LOOKUP_B64`.
- `_seed_assets_if_empty` keeps its clearing rule (a sheet uploaded by somebody
  else can still contradict itself); its docstring stops citing the shipped
  sheet's six rows.
- `_asset_shape_error`'s docstring states what is true.
- The `bad_rows` refusal lists the Asset Numbers it refused, if it does not already.

## Coverage

Server check: on a database seeded from the embedded sheet, `GET /lookup/file`
followed by `POST /lookup/upload` of the same bytes answers 200 with the same
`assets_loaded`, and every asset has both identifiers. This is the check that
would have caught it.

## Cascade

- Rule 11: `DEFAULT_LOOKUP_B64` in `server.py` is the only copy of the embedded
  sheet; `asset_lookup.xlsx` written beside a server is generated from it.
- `docs/reference/api.md`: the `/lookup/file` row's round-trip promise becomes
  true; the `/lookup/upload` row names what `bad_rows` lists, if that changes.
- `docs/tickets/103-an-asset-has-a-numeric-asset-number-a-serial-and-a-type.md`
  says the embedded sheet conforms; add one line pointing here rather than
  rewriting a landed ticket.

## Verification

- `ast.parse()` every edited Python file.
- Against a running server seeded fresh: download the sheet and upload it back;
  200.
- `py -3.12 tools/gate.py` passes.

## Done when

A fresh install's Lookup Sheet goes out and comes back unchanged, and no install
holds an asset without a Serial Number.
