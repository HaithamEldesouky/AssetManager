# 133 - An empty answer is refused out loud

**Type:** bug - **Depends on:** 131 (#308) (cascade line only: the Remote Admin bullet of `docs/reference/apps.md`) - **Found by:** the 2026-10-19 audit, section 3.2 - **Issue:** [#310](https://github.com/HaithamEldesouky/AssetManager/issues/310)

## Finding

Where a client asks for text and gets none, it either closes without a word or
sends the empty value on:

- **Remote Admin prompts close silently on an empty answer** - Cancel
  Transaction (`notifier_remote.py:719-724`), Rename Engineer (~1141), Set Own
  Password (~1179) and Reject a proposal or a whole delivery (~1904). Each
  `if not reason: return` leaves the Admin with no line saying why nothing
  happened.
- **The popup's Reject dialog sends a blank reason** (`notifier_app.py:694-700`,
  `self.on_reject(reason)` with `reason` possibly `""`). The server records it as
  "(no reason given)" (`server.py:4572`). `POST /mobile/v1/reject/<id>` refuses the
  same thing (`reason_required`, `server.py:6585`), and so does
  `POST /transactions/cancel`.
- **The Own Password window sends empty fields to the server**, which answers
  "Wrong password" (`OwnPasswordWindow`, `notifier_app.py:1502`). Log on has a
  local "All fields are required." line for the same case. The window's copy is
  also stale since 090: "Your Own Password opens your own Settings" (~1575) and
  "before Settings will open", while Settings has no door any more.

## Scope

- Each Remote Admin prompt above keeps its window open on an empty answer and
  shows one line saying what is required, the way Log on does.
- The popup's Reject dialog does not close on an empty reason; it says a reason
  is required. This is the client half of making a reason required on every door.
- The Own Password window refuses empty fields locally with the Log on wording,
  and its copy stops mentioning a Settings door.

## Not in this ticket

- The server refusing a blank reason on `POST /reject/<id>` (134). That waits
  for this ticket's Notifier to be in the field: today's Notifier sends blank
  reasons, and `notifier_pending` drops a held answer on any 4xx, so a server that
  refused first would silently discard rejections mid-rollout.

## Coverage

Client checks (`notifier`, `remote_admin` groups): each prompt with an empty
answer stays open and shows the line; the popup Reject with an empty reason does
not call `on_reject`; Own Password with an empty field makes no request.

## Cascade

- `docs/reference/apps.md`: the Notifier popup bullet and the Remote Admin
  bullet (line 56, about 12,500 characters) if they describe what an empty
  answer does. Sequenced after 131 and before 136 for line 56.

## Verification

- `ast.parse()` every edited Python file.
- In the Notifier against a running server: each prompt above with an empty
  answer stays open with the line; a popup Reject needs a reason.
- `py -3.12 tools/gate.py` passes.

## Done when

No Notifier prompt swallows an empty answer, and the desktop Notifier never sends
a blank rejection reason.
