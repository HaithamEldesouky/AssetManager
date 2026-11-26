# 143 - One `_every` for the five background loops

**Type:** refactor - structural, no behaviour change, its own commit - **Depends on:** 142 (#319) (cascade lines only: the `server_log`, `server_sync` and `server_clients` rows of `CLAUDE.md`) - **Found by:** the 2026-10-19 audit, section 4 item 3 - **Issue:** [#320](https://github.com/HaithamEldesouky/AssetManager/issues/320)

## Finding

Five background jobs, five copies of one loop - `while True: try: <step> except
Exception: pass; time.sleep(<secs>)`:

| Loop | Where | Step | Sleep |
|---|---|---|---|
| `_auto_accept_stale_pending` | `server.py:7064` | `_auto_accept_pass()` | 3600 |
| `_log_retention_loop` | `server_log.py:780` | `_log_trim()` | 3600 |
| `_client_sweep_loop` | `server_clients.py:654` | re-read threshold, `_clear_stale_clients(...)` | 3600 |
| `_cert_expiry_loop` | `server_cert.py:291` | `_cert_expiry_check()` | 86400 |
| `_sync_loop` | `server_sync.py:691` | interval check, `_sync_run(...)` | `_SYNC_TICK_SECS` |

`_start_background_jobs` (`server.py:7074`) starts each on its own thread.

## Scope

- One `_every(secs, fn)` in `server.py`, beside `_start_background_jobs`: runs
  `fn` then sleeps `secs`, forever, swallowing an exception exactly as today.
- Each module keeps its step as a plain function (`_log_trim`, a
  `_client_sweep_once`, `_cert_expiry_check`, a `_sync_tick`) and loses its loop.
  `_start_background_jobs` starts `_every(3600, _log_trim)` and so on.
- **Order within an iteration does not change**: every loop above runs first and
  sleeps after. `_sync_loop`'s seed (`_sync_state["last"] = time.time()`, so a
  just-started server waits one interval) moves to `_start_background_jobs`, run
  once before its thread starts.
- The threshold and interval re-reads stay inside the step, so a saved setting is
  still obeyed on the next tick without a restart (032, #268).
- The comments in `_start_background_jobs` explaining why each job is its own
  thread stay.

## Not in this ticket

- Logging the swallowed exceptions. That is a behaviour change and its own
  commit, as the audit says.

## Coverage

None new. Checks that reference the loop names (`grep -rn "_loop\b\|_stale_pending"
tools/`) are re-pointed at the step functions. `py -3.12 tools/gate.py --all`
green before and after.

## Cascade

- `CLAUDE.md`: the `server_sync` row says `_start_background_jobs` starts
  `_sync_loop`; the `server_log` row names "the hourly job"; the
  `server_clients` row names "the stale sweep". Correct any name that goes.
- `docs/reference/architecture.md` and `docs/reference/apps.md`: any loop name
  they cite.

## Verification

- `ast.parse()` every edited Python file.
- Against a running server: the five threads are alive after start
  (`threading.enumerate()` in the console, or a check), and a sync configured
  with a one-minute interval runs after one minute and not at start.
- `py -3.12 tools/gate.py --all` passes.

## Done when

There is one loop, five steps, and the same timing as before.
