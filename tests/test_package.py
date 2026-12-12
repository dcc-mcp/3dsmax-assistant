"""The same checks run against a source tree or an installed wheel."""

import ast
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import max_assistant

PACKAGE = Path(max_assistant.__file__).resolve().parent


class PackageTests(unittest.TestCase):
    def test_import_and_idle_close_require_only_the_standard_library(self):
        script = """
import sys
sys.path.insert(0, sys.argv[1])
import max_assistant
max_assistant.close()
assert callable(max_assistant.show) and callable(max_assistant.open_assistant)
assert not set(sys.modules).intersection({
    'dcc_assistant_host', 'qtmax', 'qtpy', 'auroraview', 'auroraview_3dsmax',
    'pymxs', 'dcc_mcp_3dsmax'
})
"""
        with tempfile.TemporaryDirectory() as cwd:
            subprocess.run(
                [sys.executable, "-I", "-B", "-S", "-c", script, str(PACKAGE.parent)],
                cwd=cwd,
                check=True,
            )

    def test_native_action_uses_the_installed_entry_point(self):
        macro = (PACKAGE / "3dsmax" / "DccMcpAssistant.mcr").read_text(encoding="ascii")
        self.assertIn('category:"DCC Buddy"', macro)
        self.assertIn(
            'on execute do python.Execute "import max_assistant; max_assistant.open_assistant()"',
            macro,
        )
        self.assertNotIn("sys.path", macro)

    def test_native_sdk_is_only_accessed_through_the_adapter(self):
        modules = set()
        for path in PACKAGE.glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom) and node.module:
                    modules.add(node.module.split(".")[0])
                if isinstance(node, ast.Import):
                    modules.update(alias.name.split(".")[0] for alias in node.names)
        self.assertIn("auroraview_3dsmax", modules)
        self.assertFalse(modules & {"auroraview", "qtmax", "qtpy", "pymxs", "PySide2", "PySide6"})
