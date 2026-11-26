# 115 - The Mobile Notifier shows the Engineer their history

**Type:** feature · **Depends on:** 114 · **Issue:** [#291](https://github.com/HaithamEldesouky/AssetManager/issues/291)

Part of the Mobile Notifier (ADR-0023). Tickets 106-117.

114 is a dependency because both edit the app's navigation and the same
`docs/reference/apps.md` section; sequence them.

## Scope

- History screen from `GET /mobile/v1/history`: the Engineer's own
  Transactions, last 90 days, newest first, 50 per page with "load more",
  filter by state (Pending, Confirmed, Rejected, Cancelled).
- Each row: Asset Number and Serial Number first, then type, Direction, time,
  state with its Origin (`Confirmed (mobile)` and so on, as 107 words it), and
  the reason for a Rejected or Cancelled row.
- Read-only. An unknown state value is shown raw (ADR-0023).

## Coverage

Kotlin unit tests: paging appends; an unknown state renders raw.

## Cascade

- `docs/reference/apps.md` Mobile Notifier section: the history screen.

## Verification

- Against a running server with more than 50 Transactions for one Engineer:
  page through, filter, and compare with the desktop Notifier's history.

## Done when

An Engineer can read their own last 90 days of Transactions on the phone.
