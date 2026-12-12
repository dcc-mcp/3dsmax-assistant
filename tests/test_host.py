"""Exercise the native lifecycle without importing Qt, Max or a renderer."""

import os
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import auroraview_3dsmax
from dcc_assistant_host import bundle, qt_assistant_panel, qt_layout, surface

import max_assistant
from max_assistant import _host

with patch.dict(os.environ, AURORAVIEW_DISABLE_WARMUP="1"):
    import auroraview


class Widget:
    def __init__(self, parent=None):
        self.setProperty = Mock()

    def thread(self):
        return threading.main_thread()


class Dock:
    """Qt delivers close events synchronously and destroys the dock later."""

    def __init__(self, title, owner):
        self.title = title
        self.events = owner.events
        self.destroyed = Mock()
        self.setAttribute = Mock()
        self.setObjectName = Mock()
        self.hide = Mock()
        self.setWidget = Mock()
        self.setFloating = Mock(side_effect=lambda value: self.events.append("float"))
        self.show = Mock(side_effect=lambda: self.events.append("show"))
        self.raise_ = Mock(side_effect=lambda: self.events.append("raise"))
        self.deleteLater = Mock()

    def widget(self):
        return self.setWidget.call_args[0][0]

    def closeEvent(self, event):
        pass

    def close(self, accepted=True):
        self.closeEvent(SimpleNamespace(isAccepted=lambda: accepted))

    def destroy(self):
        self.destroyed.connect.call_args[0][0](self)


class HostTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.temp = stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(patch.object(tempfile, "tempdir", self.temp))
        stack.enter_context(patch.object(_host, "_webview_profile", None))
        stack.enter_context(patch.dict(os.environ, DCC_BUDDY_AUTOSTART="0"))
        self.events = []
        self.owner = Widget()
        self.owner.events = self.events
        self.owner.addDockWidget = Mock(side_effect=lambda *args: self.events.append("add"))
        self.owner.removeDockWidget = Mock()
        self.owner.width = Mock(return_value=1200)
        self.owner.height = Mock(return_value=1000)
        self.owner.resizeDocks = Mock()
        self.qtmax = SimpleNamespace(GetQMaxMainWindow=Mock(return_value=self.owner))
        self.core = SimpleNamespace(
            Qt=SimpleNamespace(WA_DeleteOnClose=1, RightDockWidgetArea=2),
            QThread=SimpleNamespace(currentThread=threading.current_thread),
            QCoreApplication=SimpleNamespace(instance=lambda: self.owner),
        )
        self.entry = Path(self.temp) / "index.html"
        self.entry.touch()
        self.view = stack.enter_context(patch.object(auroraview, "QtWebView"))
        self.factory = stack.enter_context(
            patch.object(
                auroraview_3dsmax, "create_frontend", wraps=auroraview_3dsmax.create_frontend
            )
        )
        self.create_panel = Mock(side_effect=self.make_panel)
        self.fit = Mock(side_effect=lambda *a, **kw: self.events.append("fit"))
        self.server = Mock()
        self.server.get_server.return_value = None
        self.server.start_server.side_effect = lambda **kw: self.events.append("start")
        self.hwnd = Mock(return_value=77)
        runtime = SimpleNamespace(windows=SimpleNamespace(getMAXHWND=self.hwnd))
        modules = {
            "qtmax": self.qtmax,
            "qtpy": SimpleNamespace(
                QtCore=self.core,
                QtWidgets=SimpleNamespace(QDockWidget=Dock, QMainWindow=Widget, QWidget=Widget),
            ),
            "qtpy.QtCore": self.core,
            "dcc_assistant_host.qt_assistant_panel": SimpleNamespace(
                create_panel=self.create_panel
            ),
            "dcc_assistant_host.qt_layout": SimpleNamespace(fit_initial_panel=self.fit),
            "dcc_mcp_3dsmax.server": self.server,
            "pymxs": SimpleNamespace(runtime=runtime),
        }
        stack.enter_context(patch.dict(sys.modules, modules))
        stack.callback(auroraview_3dsmax.unregister)
        stack.callback(self.cleanup_profile)
        stack.callback(max_assistant.close)

    def cleanup_profile(self):
        if _host._webview_profile is not None:
            _host._webview_profile.cleanup()

    def make_panel(self, create_view, *, read_context, parent):
        self.assertIs(read_context, _host.read_context)
        self.assertIsInstance(parent, Dock)
        self.events.append("create")
        panel = Widget(parent)
        surface.create_child_view(create_view, panel, self.entry)
        panel.assistant = Mock()
        panel.dispose = Mock()
        panel.assistant.host_shown.side_effect = lambda: self.events.append("shown")
        return panel

    def test_macro_orders_native_start_and_guards_reentrant_calls(self):
        def reenter(*args):
            self.events.append("add")
            self.assertIsNone(max_assistant.open_assistant())
            self.assertIsNone(max_assistant.show())

        self.owner.addDockWidget.side_effect = reenter
        os.environ.update(
            DCC_BUDDY_AUTOSTART="1", DCC_MCP_GATEWAY_PORT="9020", DCC_MCP_REGISTRY_DIR=self.temp
        )
        dock = max_assistant.open_assistant()
        self.assertEqual(
            self.events, ["add", "float", "create", "show", "shown", "fit", "raise", "start"]
        )
        self.owner.addDockWidget.assert_called_once_with(self.core.Qt.RightDockWidgetArea, dock)
        dock.setAttribute.assert_called_once_with(self.core.Qt.WA_DeleteOnClose)
        dock.setFloating.assert_called_once_with(True)
        dock.widget().setProperty.assert_called_once_with("NoMaxAccelerators", True)
        self.fit.assert_called_once_with(dock, self.owner, self.core, resize_height=True)
        self.server.start_server.assert_called_once_with(
            port=0,
            gateway_port=9020,
            registry_dir=self.temp,
            dcc_pid=os.getpid(),
            dcc_window_handle=77,
        )

    def test_existing_dock_keeps_user_layout_and_adapter(self):
        self.qtmax.DisableMaxAcceleratorsOnFocus = Mock()
        dock = max_assistant.open_assistant()
        self.qtmax.DisableMaxAcceleratorsOnFocus.assert_called_once_with(dock.widget(), True)
        dock.widget().setProperty.assert_not_called()
        os.environ["DCC_BUDDY_AUTOSTART"] = "1"
        self.assertIs(max_assistant.show(floating=True), dock)
        self.server.get_server.assert_not_called()
        self.server.get_server.return_value = SimpleNamespace(is_running=False)
        self.assertIs(max_assistant.open_assistant(), dock)
        self.server.start_server.assert_not_called()
        self.hwnd.assert_not_called()
        self.create_panel.assert_called_once()
        self.fit.assert_called_once()
        dock.setFloating.assert_not_called()
        self.assertEqual(dock.raise_.call_count, 3)

    def test_shared_panel_sizes_and_attaches_only_after_registration(self):
        class SizedDock(Dock):
            logicalDpiX = Mock(return_value=96)
            isFloating = Mock(return_value=False)
            width = Mock(return_value=380)
            height = Mock(return_value=500)

        self.core.Qt.Horizontal, self.core.Qt.Vertical = 3, 4
        self.core.QTimer = Mock()
        qt = sys.modules["qtpy"].QtWidgets
        qt.QDockWidget, qt.QWidget, qt.QVBoxLayout = SizedDock, Widget, Mock()
        sys.modules["dcc_assistant_host.qt_assistant_panel"] = qt_assistant_panel
        sys.modules["dcc_assistant_host.qt_layout"] = qt_layout
        view = self.view.return_value
        view.is_loading, view.current_url = False, surface.assistant_entry_url()
        tick = self.core.QTimer.return_value.timeout.connect
        with ExitStack() as stack:
            stack.enter_context(patch.object(bundle, "packaged_entry", return_value=self.entry))
            session = stack.enter_context(patch.object(surface, "DesktopSession"))
            bridge = stack.enter_context(patch.object(surface, "WebBridge"))
            dock = max_assistant.show()
            profile = _host._webview_profile.name
            self.factory.assert_called_once_with(
                frontend=self.entry,
                parent=dock.widget(),
                embed_mode="child",
                debug=False,
                allow_file_protocol=False,
                context_menu=False,
                allow_new_window=False,
                capture_file_drop=False,
                data_directory=profile,
            )
            self.view.assert_called_once_with(
                parent=dock.widget(),
                url="https://auroraview.localhost/index.html",
                asset_root=str(self.entry.resolve().parent),
                embed_mode="child",
                dev_tools=False,
                allow_file_protocol=False,
                context_menu=False,
                allow_new_window=False,
                capture_file_drop=False,
                data_directory=profile,
            )
            self.assertEqual(
                self.owner.resizeDocks.call_args_list,
                [call([dock], [380], 3), call([dock], [500], 4)],
            )
            poll = tick.call_args[0][0]
            poll()
            session.assert_not_called()
            identity = "16cd04db-a597-47a3-91da-7175d80bcb71"
            self.server.get_server.return_value = SimpleNamespace(
                dcc_pid=os.getpid(), instance_id=identity, is_running=True
            )
            poll()
            session.assert_called_once_with(identity, dcc_type="3dsmax")
            self.assertIs(bridge.call_args[1]["read_context"], _host.read_context)
            bridge.return_value.install.assert_called_once_with()
            max_assistant.close()
            self.core.QTimer.return_value.stop.assert_called_once_with()
            bridge.return_value.close.assert_called_once_with()
            view.close.assert_called_once_with()

    def test_close_reopen_and_deferred_destruction(self):
        dock = max_assistant.show(floating=True)
        panel = dock.widget()
        profile = Path(self.view.call_args[1]["data_directory"])
        self.assertTrue(profile.is_dir())
        self.assertEqual(profile.parent, Path(self.temp))
        dock.close(accepted=False)
        self.assertIs(max_assistant.show(), dock)
        panel.dispose.assert_not_called()
        max_assistant.close()
        max_assistant.close()
        panel.dispose.assert_called_once_with()
        replacement = max_assistant.show()
        self.assertIsNot(replacement, dock)
        self.assertEqual(self.view.call_args[1]["data_directory"], str(profile))
        dock.destroy()
        self.assertIs(max_assistant.show(), replacement)
        panel.dispose.assert_called_once_with()
        second_panel = replacement.widget()
        replacement.destroy()
        second_panel.dispose.assert_called_once_with()
        self.assertIsNone(_host._window)
        self.server.stop_server.assert_not_called()

    def test_failed_sizing_rolls_back_and_allows_retry_before_autostart(self):
        os.environ["DCC_BUDDY_AUTOSTART"] = "1"
        self.fit.side_effect = RuntimeError("sizing failed")
        with self.assertRaisesRegex(RuntimeError, "sizing failed"):
            max_assistant.open_assistant()
        failed = self.owner.addDockWidget.call_args[0][1]
        failed.setWidget.call_args[0][0].dispose.assert_called_once_with()
        self.owner.removeDockWidget.assert_called_once_with(failed)
        failed.deleteLater.assert_called_once_with()
        self.assertIsNone(_host._window)
        self.server.get_server.assert_not_called()
        self.fit.side_effect = None
        recovered = max_assistant.open_assistant()
        failed.destroy()
        self.assertIs(max_assistant.show(), recovered)
        self.server.start_server.assert_called_once()

    def test_failed_panel_creation_is_cleaned_up(self):
        self.create_panel.side_effect = RuntimeError("no bundle")
        self.owner.removeDockWidget.side_effect = RuntimeError("owner destroyed")
        with self.assertRaisesRegex(RuntimeError, "no bundle"):
            max_assistant.show()
        failed = self.owner.addDockWidget.call_args[0][1]
        failed.setObjectName.assert_called_with("")
        failed.deleteLater.assert_called_once_with()
        self.fit.assert_not_called()
        self.assertIsNone(_host._window)

    def test_no_window_and_worker_thread_do_not_touch_the_adapter(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            for entry in (max_assistant.show, max_assistant.open_assistant):
                with self.assertRaisesRegex(RuntimeError, "UI thread"):
                    pool.submit(entry).result()
        self.qtmax.GetQMaxMainWindow.assert_not_called()
        self.qtmax.GetQMaxMainWindow.return_value = None
        with self.assertRaisesRegex(RuntimeError, "main window"):
            max_assistant.open_assistant()
        self.create_panel.assert_not_called()
        self.server.get_server.assert_not_called()

    def test_no_autostart_if_dock_closes_during_sizing(self):
        os.environ["DCC_BUDDY_AUTOSTART"] = "1"
        self.fit.side_effect = lambda *a, **kw: max_assistant.close()
        self.assertIsNone(max_assistant.open_assistant())
        self.server.get_server.assert_not_called()

    def test_panel_returned_after_native_close_is_disposed_without_binding(self):
        panel = Mock()

        def close_during_creation(factory, *, read_context, parent):
            parent.close()
            return panel

        self.create_panel.side_effect = close_during_creation
        os.environ["DCC_BUDDY_AUTOSTART"] = "1"
        self.assertIsNone(max_assistant.open_assistant())
        self.assertIsNone(_host._window)
        panel.dispose.assert_called_once_with()
        panel.assistant.host_shown.assert_not_called()
        self.server.get_server.assert_not_called()

    def test_close_during_reuse_does_not_raise_a_deleted_dock(self):
        dock = max_assistant.show()
        dock.show.side_effect = dock.destroy
        os.environ["DCC_BUDDY_AUTOSTART"] = "1"
        self.assertIsNone(max_assistant.open_assistant())
        dock.raise_.assert_called_once_with()
        self.server.get_server.assert_not_called()

    def test_invalid_native_handle_never_registers_and_can_retry(self):
        os.environ["DCC_BUDDY_AUTOSTART"] = "1"
        self.hwnd.return_value = 0
        with self.assertRaisesRegex(RuntimeError, "native main window"):
            max_assistant.open_assistant()
        self.server.start_server.assert_not_called()
        self.hwnd.return_value = 55
        self.assertIsNotNone(max_assistant.open_assistant())
        self.assertEqual(self.server.start_server.call_args[1]["dcc_window_handle"], 55)
        self.create_panel.assert_called_once()
