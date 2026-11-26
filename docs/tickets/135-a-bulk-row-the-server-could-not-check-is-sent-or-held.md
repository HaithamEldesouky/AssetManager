# 135 - A Bulk submit row the server could not check is sent or held

**Type:** bug - **Depends on:** none - **Found by:** the 2026-10-19 audit, section 3.2 - **Issue:** [#312](https://github.com/HaithamEldesouky/AssetManager/issues/312)

## Finding

Storekeeper, Bulk submit, server unreachable: an asset scanned while the lookup
could not be asked is queued with `"known": False`
(`storekeeper_bulk.py` ~246-249), the same flag as an asset the sheet does not
hold. From there it is treated as unknown:

- the scan line says "could not be checked - the server is unreachable"
  (~265-268), but the count under it says "1 not in the lookup sheet and will be
  reported" (`_bulk_paint`, ~300-305);
- Submit sends only known rows (`"Submit" if n == unknown else f"Submit {n -
  unknown}"`), so the unchecked row is never sent and never reaches
  `pending_buffer.json` (audit: buffer 4 -> 4, queue stays at 1);
- nothing says the row is not saved anywhere. Closing the app loses it.

#95 made known rows survive an unreachable server through the offline buffer; an
unchecked row falls outside that.

## Scope

- A third state for a queued row: **unchecked**, beside known and not-in-sheet.
  The tree shows it as such, and the count line counts it on its own ("1 not
  checked - the server is unreachable").
- Submit sends unchecked rows with the known ones. The server decides rule 6, as
  it does for every Transaction (`_create_transaction`); a `not_in_lookup`
  refusal is reported the way a single submit reports it. Still unreachable, the
  row goes to the offline buffer like a known row (#95).
- The Submit button's count includes unchecked rows.

## Not in this ticket

- Re-checking unchecked rows against the sheet when the server comes back before
  Submit. Possible later; not needed for the row to stop being lost.

## Coverage

Client check (`storekeeper` group):
scan with the lookup offline, assert the row is unchecked and the count line says
so; Submit with the server still down, assert the row is in `pending_buffer.json`;
Submit with the server up, assert it is sent.

## Cascade

- `docs/reference/apps.md`: the Bulk Scan Mode bullet (line 12) describes what an
  unchecked row does.

## Verification

- `ast.parse()` every edited Python file.
- In the Storekeeper with the server stopped: scan, Submit, see the row in the
  buffer; start the server and see it flushed.
- `py -3.12 tools/gate.py` passes.

## Done when

A row scanned while the server was down is either sent or held, and is never
counted as not in the sheet.
