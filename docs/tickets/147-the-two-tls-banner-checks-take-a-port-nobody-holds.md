# 147 - The two TLS banner checks take a port nobody else holds

**Type:** test fix - checks only, no product code - **Depends on:** - - **Found by:** the orchestrator, landing 137 (#314) on 2026-10-26 - **Issue:** [#329](https://github.com/HaithamEldesouky/AssetManager/issues/329)

## Finding

`py -3.12 tools/gate.py --all` went red twice on the server group with:

    the banner never went green over a port that is answering - nothing below is a check

The check is `check_a_quiet_tick_paints_nothing` in
`tools/server_checks/tls.py:708`. It starts a stub `HTTPServer` on the fixed port
`59997` (`tls.py:753`) and expects the console banner to go green over it. Each
time a retry passed with no code change; one of the two refused 137's land. A second check in the same
file binds the fixed port `59996` (`tls.py:914`) the same way.

A fixed port is shared state between everything running on the machine: another
shard, a second gate run, a stub a crashed run left behind. If the bind fails the
check skips, which is safe. The case that is not safe is a bind that succeeds while
something else also answers on that port - `HTTPServer` sets `SO_REUSEADDR`, which on
Windows lets a second socket bind a port already in use - so the banner's probe can
reach a listener that is not this check's stub. That is a candidate cause, not a
proven one; the gate's own notes (`tools/gate.py:81-99`) already record load-only
flakes in the console groups, and this may be one more of them.

## Scope

- Both checks take an ephemeral port: bind `("127.0.0.1", 0)` and read the port
  back from `httpd.server_address[1]`, then set `M.PORT` (and whatever the 59996
  check points at) to it. Keep the existing `skip(...)` if the bind fails.
- Nothing else about either check changes: the same stub, the same assertions, the
  same order, including the leg where the listener is taken away and the banner has
  to move.
- If, while doing this, the cause turns out to be load rather than the port (the
  check still flakes on an ephemeral port under `--all`), say so on the issue and
  stop; a timing change is a different ticket.

## Not in this ticket

- `SHARD_CAP` or any other sharding change in `tools/gate.py`.
- Any change to `_health_fill`, the banner, or the refresh tick in the console.

## Coverage

The two checks are the coverage. The server group runs green alone and under
`py -3.12 tools/gate.py --all`.

## Cascade

None expected: no fact moves in prose. If `docs/reference/tooling.md` names either
port, update it in the same commit.

## Verification

- `ast.parse()` `tools/server_checks/tls.py`.
- The server group green alone, then `py -3.12 tools/gate.py --all` green.
- `grep -n "5999[67]" tools/` finds nothing.

## Done when

Neither TLS banner check binds a fixed port.
