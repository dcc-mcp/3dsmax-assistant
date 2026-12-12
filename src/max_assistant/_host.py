"""One DCC Buddy panel for the current registered 3ds Max process."""

import os
import sys
import tempfile
from functools import partial

_window = None
_webview_profile = None
_opening = False


def read_context():
    """Observe one in-process server snapshot. SourceContext validates the full UUID."""
    from dcc_assistant_host.context import SourceContext

    getter = getattr(sys.modules.get("dcc_mcp_3dsmax.server"), "get_server", None)
    instance_id = None
    try:
        server = getter() if callable(getter) else None
        if server is not None and server.dcc_pid == os.getpid() and server.is_running:
            instance_id = server.instance_id
    except (AttributeError, RuntimeError):
        # The adapter may be shutting down while the bridge polls its scope.
        pass
    return SourceContext(instance_id=instance_id, source="3dsmax-panel", dcc="3dsmax")


def open_assistant():
    """MAXScript entry. Only explicit standalone launches may start the Max MCP server."""
    standalone = os.environ.get("DCC_BUDDY_AUTOSTART") == "1"
    return _open(floating=standalone, autostart=standalone)


def show(*, floating=False):
    """Show or raise the panel without starting the Max MCP server."""
    return _open(floating=floating, autostart=False)


def _open(*, floating, autostart):
    from auroraview_3dsmax import require_ui_thread

    global _opening
    require_ui_thread()
    if _opening:
        return _window.widget if _window is not None else None
    _opening = True
    try:
        dock = _window
        if dock is None:
            dock = _create_dock(floating)
        else:
            dock.widget.show()
            if not dock.closed:
                dock.widget.raise_()
        # Native creation and sizing can both pump events. Never install a
        # second pump before the native stack unwinds or after the dock closes.
        if autostart and not dock.closed:
            _start_if_needed()
        return None if dock.closed else dock.widget
    finally:
        _opening = False


def _start_if_needed():
    from dcc_mcp_3dsmax.server import get_server, start_server

    if get_server() is not None:  # Includes a pending launch owned by Max.
        return
    from auroraview_3dsmax import get_max_window_handle

    start_server(
        port=0,
        gateway_port=int(os.environ.get("DCC_MCP_GATEWAY_PORT", "9765")),
        registry_dir=os.environ.get("DCC_MCP_REGISTRY_DIR"),
        dcc_pid=os.getpid(),
        dcc_window_handle=get_max_window_handle(),
    )


def close():
    """Release our dock and bridge. Other users of the host retain their resources."""
    if _window is not None:
        _window.close()


def _release(dock):
    global _window
    if _window is dock:
        _window = None
    if dock.content is not None:
        dock.content.dispose()


def _create_dock(floating):
    from auroraview_3dsmax import MaxDock, create_frontend
    from dcc_assistant_host.qt_assistant_panel import create_panel
    from dcc_assistant_host.qt_layout import fit_initial_panel

    global _window, _webview_profile
    dock = MaxDock("DCC Buddy", "DccBuddy3dsMaxAssistant", floating=floating, on_close=_release)
    try:
        if dock.closed:
            return dock
        if _webview_profile is None:
            # WebView2 may retain file handles across immediate dock reopens.
            _webview_profile = tempfile.TemporaryDirectory(prefix="dcc-buddy-max-")
        factory = partial(create_frontend, data_directory=_webview_profile.name)
        panel = create_panel(factory, read_context=read_context, parent=dock.widget)
        # Qt may deliver close events while the WebView constructor pumps messages.
        if dock.closed:
            panel.dispose()
            return dock
        dock.set_content(panel)
        if dock.closed:
            return dock
        _window = dock
        dock.widget.show()
        if not dock.closed:
            panel.assistant.host_shown()
            fit_initial_panel(dock.widget, dock.owner, dock.qt_core, resize_height=True)
        if not dock.closed:
            dock.widget.raise_()
        return dock
    except Exception:
        dock.abort()
        raise
