# 129 - Add an Engineer closes cleanly after "Yes" to save

**Type:** bug - **Depends on:** none - **Found by:** the 2026-10-19 audit, 3.1 item 2 - **Issue:** [#306](https://github.com/HaithamEldesouky/AssetManager/issues/306)

## Finding

Server GUI, Manage Users > Add an Engineer: type a name, press Cancel, answer
"Yes" to "Save them now?". The Engineer is added, then the console reports "That
action did not complete." and Tk raises:

```
TclError: invalid command name ".!toplevelNN.!toplevel.!frame3.!entry"
```

Stack: `server_gui.py:487 close <- gui_users.py:1017 dlg_save_unsaved <-
gui_users.py:1012 dlg_unsaved`. Reproduced in both passes of the click-through.

Cause: `close()` in `_track_unsaved` (`server_gui.py` ~477-491) calls
`entry.save()`, which is `dlg_save_unsaved` (`gui_users.py:1014-1017`). That calls
`do_add()`, and a successful `do_add()` ends with `dlg_close()` - the same
`close()`, re-entered - which destroys the dialog. Control then returns to
`dlg_save_unsaved`, whose `return not dlg_unsaved()` reads `dlg_name_e.get()` on
the destroyed entry.

## Scope

- `dlg_save_unsaved` answers whether the save succeeded without reading a widget
  the save may have destroyed: have `do_add` return True/False and return that.
- The outer `close()` must not call `win.destroy()` on a window the save already
  destroyed. Check `winfo_exists()` or let `do_add` skip its own `dlg_close()`
  when called from the unsaved prompt - whichever keeps the Add button's own
  path unchanged.
- Look at the other `_track_unsaved` users in `gui_*.py` for the same shape (a
  save that closes its own window), and fix any found the same way. Name them in
  the commit.

## Coverage

A server check in the console group that opens Add an Engineer, types a name,
invokes Cancel with `askyesnocancel` patched to True, and asserts: no Tk
callback error, the Engineer exists, the dialog is gone.

## Cascade

None.

## Verification

- `ast.parse()` every edited Python file.
- In the console: Add an Engineer > type > Cancel > Yes adds the Engineer with no
  error line; Cancel > No discards; Cancel > Cancel keeps the dialog open.
- `py -3.12 tools/gate.py` passes.

## Done when

Saving from the unsaved prompt adds the Engineer and closes the dialog without an
error.
