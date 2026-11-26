# 144 - The frozen server path and the installer's exe payload go

**Type:** refactor - structural, no behaviour change, its own commit - **Depends on:** none - **Found by:** the 2026-10-19 audit, section 4 item 4 - **Issue:** [#321](https://github.com/HaithamEldesouky/AssetManager/issues/321)

Lands before 146, which edits `installer.py`'s `fetch_members` on the lines
directly above `_bundled_path`.

## Finding

Rules 12 and 14 left no exe path for the apps: since 061 nothing builds
`AssetServer.exe`, `StorekeeperApp.exe` or `NotifierApp.exe` (`package.ps1`'s own
header says PyInstaller builds `AssetManager_Setup.exe` and nothing else). Code for
running as one remains:

- `server.py:333-336` - `BASE_DIR` from `sys.executable` when `sys.frozen`.
- `server.py:7272-7278` - hiding the console window when frozen.
- `installer.py:22-27` - `BUNDLED_EXES`, under a comment that already says
  "nothing builds these since 061".
- `installer.py:381-390` - `_bundled_path`, its only caller the `"exe"` branch.
- `installer.py:401-409` - `_payload_mode` answering `"exe"` when an exe is in the
  payload; `installer.py:502-505` - the `"exe"` install branch; `installer.py:1101`
  - the error text naming `BUNDLED_EXES[key]`.

## Scope

- Delete the two `server.py` blocks; `BASE_DIR` is the script's directory.
- Delete `BUNDLED_EXES`, `_bundled_path`, the `"exe"` answer of `_payload_mode`
  and the `"exe"` branch; the error text at ~1101 names only the source payload.
- **Keep every `sys.frozen` test about the installer itself** (`installer.py`
  ~105, ~238, ~386-397 `_payload_root`, ~477): `AssetManager_Setup.exe` is
  frozen, and those decide where its own payload is.
- Confirm first that nothing builds a frozen server: `grep -rn -i pyinstaller`
  over `tools/` should find only the installer's build.

## Not in this ticket

- The `AssetServer.exe` branches in the deployment scripts under `tools/`
  (`install-iis.ps1`, `_deploy.ps1`, `migrate.ps1`, `deploy-checks.ps1`). A host
  in the field may still be an exe install from before 061, and those scripts are
  what move it. Removing them needs that fact checked first, and is a ticket of
  its own.

## Coverage

None new. `tools/client_checks/install.py` may exercise `_payload_mode`'s exe
answer; re-point or drop that leg, and say which. `py -3.12 tools/gate.py` green
before and after.

## Cascade

- `docs/reference/files-on-disk.md:29`: "When `getattr(sys, 'frozen', False)` is
  True, all paths are relative to `sys.executable`" - becomes: paths are relative
  to the script's directory.
- `docs/reference/tooling.md` (~1679) describes a check that sets `sys.frozen` on
  the installer module; it stays if that check stays.
- `installer.py` is CRLF; check `git diff --stat` before staging.

## Verification

- `ast.parse()` every edited Python file.
- A source-mode install from a built `AssetManager_Setup.exe` still installs each
  client (`py -3.12 tools/gate.py` covers the install group).
- `py -3.12 tools/gate.py` passes.

## Done when

No app carries code for running as an exe that nothing builds; the installer still
knows it is one.
