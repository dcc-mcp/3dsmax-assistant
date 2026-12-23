# DCC Buddy for 3ds Max

`3dsmax-assistant` 0.1.0 provides a MAXScript action and one native Qt dock per
3ds Max process. The Python import is `max_assistant`. Importing it creates no
window, loads no host SDK and starts no service.

## Requirements

- Interactive 3ds Max on Windows, including Max 2022 with Python 3.7.
- The wheel requires `dcc-assistant-host==0.1.0`. Use a release of that wheel
  containing the verified web bundle. The shared host owns the web assets,
  bridge, session transport and initial sizing.
- The native dependency is
  [`auroraview-3dsmax==0.1.2`](https://github.com/try-auroraview/auroraview-3dsmax).
  It supplies the dock, UI thread checks, window handle, shortcut handoff
  and `create_frontend` factory. It requires `auroraview[qt]>=0.5.22,<0.6.0`.
  Supply the approved Core wheel, QtPy, their dependencies, and WebView2.
  Use the PySide binding shipped with Max. Python 3.7 also needs
  `typing-extensions`.
- Connected chat requires the `dcc_mcp_3dsmax` adapter in this process,
  the local Gateway, a configured provider and an authorized Desktop or
  DCC Buddy service session. The running adapter must report this process's
  PID and a full, nonzero instance UUID. Missing or stale registrations
  leave the panel disconnected. The panel never selects another editor.

## Install

Use the offline DCC Buddy installer to stage the verified kit. Its active
Python directory is `<prefix>/current/python`. The installer manages files
under its prefix. Configure Max's search paths separately, as described below.

To prepare a manual staging directory, put the assistant, shared host,
AuroraView adapter and all transitive wheels in `wheelhouse`. Use an
interpreter matching the Max Python version and architecture outside Max.

```powershell
python -m pip install --no-index --find-links .\wheelhouse --only-binary=:all: `
    --target .\stage\python 3dsmax-assistant==0.1.0
```

The kit includes the following Python packages. Provision the Core native
wheel, QtPy and their dependencies on Max's Python path separately when
using the offline kit. The manual pip command stages those dependencies too.

```text
python/
  max_assistant/
    __init__.py
    _host.py
    3dsmax/DccMcpAssistant.mcr
  dcc_assistant_host/
    _web/
  auroraview_3dsmax/
```

Make the staged `python` directory and host dependencies available on Max's
Python search path. Copy `DccMcpAssistant.mcr` to the selected profile's
`#userMacros` directory, or point `ADSK_3DSMAX_MACROS_ADDON_DIR` at the
packaged `max_assistant/3dsmax` directory for that launch. Use one registration
method. The macro needs no checkout or path edits.

## Open and close

Assign **DCC Buddy** in the **DCC Buddy** action category to a menu, toolbar
or shortcut. The action calls `max_assistant.open_assistant()`. From a Python
callback on the Max UI thread, use the following entry points.

```python
import max_assistant

dock = max_assistant.show(floating=True)
# Later, when unloading the panel
max_assistant.close()
```

`show()` requests a right-hand dock. The shared layout can float it if Max
leaves too little space. `floating=True` applies at creation. Reopening a
live dock raises it and preserves its current layout. WebView2 reuses one
temporary profile for the process across dock reopens.

For Desktop sessions, enable `DCC_BUDDY_EMBEDDED_ASSISTANT=1` on Desktop
and start the Max MCP server through your normal integration. Max and the
session provider must use the same per-user `CUEMESH_HOME`.

For a standalone launch, install the kit with its local service and set
`DCC_BUDDY_AUTOSTART=1` for the Max process before invoking the action.
It requests a floating dock and waits for native creation, display and sizing
to finish before starting an absent Max MCP server with the current PID and main
window handle. It respects `DCC_MCP_GATEWAY_PORT` (default `9765`) and
`DCC_MCP_REGISTRY_DIR`. An existing or pending registration is left alone.
Calling `show()` directly never starts the Max MCP server. In standalone
mode, the shared host can launch the packaged service on a session read.
The Python wheels alone do not include that service.

## Uninstall

Close the dock or call `max_assistant.close()` on the UI thread. This releases
the panel and its bridge. The Max MCP server and Desktop retain their own
lifetimes. The AuroraView adapter can be shared by multiple tools. Its last
consumer can call `auroraview_3dsmax.unregister()` on the Max UI thread.
Exit Max before removing files. Remove the macro copy or launch
path and the Python search path added for this deployment. Then use the
installer's `uninstall` command for the same prefix, or remove the dedicated
manual staging directory. Keep dependencies used by other deployments.

## Build and test

Build the pure Python wheel outside Max with `python -m build` using a
modern build environment such as Python 3.12 with the `build` frontend.
Install the resulting wheel and its dependencies in a clean test
environment, then run `python -B -m unittest discover -s tests -v` from the
checkout. The tests use temporary directories and simulated host APIs.
They do not exercise Max's ActionItem registration, native focus, actual
screen geometry, WebView2 rendering or live Desktop authorization.
