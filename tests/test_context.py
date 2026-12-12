"""Registration checks use the installed shared host and no DCC SDK."""

import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID

from max_assistant import _host

SERVER = "dcc_mcp_3dsmax.server"
INSTANCE = "f9c1f801-b640-49bc-86eb-830ed5c3d107"


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.server = SimpleNamespace(dcc_pid=os.getpid(), instance_id=INSTANCE, is_running=True)
        self.get_server = Mock(return_value=self.server)
        self.adapter = SimpleNamespace(get_server=self.get_server)
        modules = patch.dict(sys.modules, {SERVER: self.adapter})
        modules.start()
        self.addCleanup(modules.stop)

    def test_read_one_live_snapshot_per_poll(self):
        self.server.instance_id = INSTANCE.upper()
        context = _host.read_context()
        self.get_server.assert_called_once_with()
        self.assertEqual(context.instance_id, INSTANCE)
        self.assertEqual((context.dcc, context.source), ("3dsmax", "3dsmax-panel"))
        self.server.instance_id = UUID("fd159c6d-e648-4d39-89be-7ac56019ad74")
        self.assertEqual(_host.read_context().instance_id, str(self.server.instance_id))
        self.server.is_running = False
        self.assertIsNone(_host.read_context().instance_id)

    def test_no_fallback_to_another_process_or_unconfirmed_registration(self):
        for pid in (os.getpid() + 1, None, 0):
            with self.subTest(pid=pid):
                self.server.dcc_pid = pid
                self.assertIsNone(_host.read_context().instance_id)
        del self.server.dcc_pid
        self.assertIsNone(_host.read_context().instance_id)
        self.get_server.return_value = None
        self.assertIsNone(_host.read_context().instance_id)
        self.get_server.side_effect = RuntimeError("adapter unloading")
        self.assertIsNone(_host.read_context().instance_id)
        del sys.modules[SERVER]
        self.assertIsNone(_host.read_context().instance_id)
        self.assertNotIn(SERVER, sys.modules)

    def test_incomplete_and_invalid_ids_are_disconnected(self):
        for value in (None, INSTANCE[:8], INSTANCE.replace("-", ""), UUID(int=0), "invalid"):
            with self.subTest(value=value):
                self.server.instance_id = value
                self.assertIsNone(_host.read_context().instance_id)
