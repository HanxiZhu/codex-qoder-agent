import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import qoder_agent as agent


class DelegateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = Path(directory.name)
        self.cli = self.cwd / "fake-qoder"
        env = patch.dict(os.environ, {"QODER_BIN": str(self.cli)})
        env.start()
        self.addCleanup(env.stop)

    def fake_cli(self, code):
        self.cli.write_text(f"#!{sys.executable}\n" + code)
        self.cli.chmod(0o700)

    def test_modes_and_literal_stdin(self):
        self.fake_cli(
            "import json, os, sys\n"
            "args = sys.argv[1:]\n"
            "record = [args, sys.stdin.read(), os.getcwd()]\n"
            "print(json.dumps(dict(subtype='success', result=json.dumps(record))))\n"
        )
        task = "--help\n检查带有 $(date) 的一行"
        for mode in agent.INSTRUCTIONS:
            with self.subTest(mode=mode):
                args, received, cwd = json.loads(asyncio.run(agent.delegate(task, mode, str(self.cwd))))
                self.assertEqual(received, task)
                self.assertEqual(Path(cwd), self.cwd.resolve())
                self.assertIn("--strict-mcp-config", args)
                self.assertEqual(args[args.index("--permission-mode") + 1], "bypass_permissions")
                self.assertNotIn("--allowed-tools", args)
                tools = args[args.index("--tools") + 1 : args.index("-p")]
                if mode == "run":
                    self.assertEqual(tools, ["default"])
                else:
                    self.assertEqual(set(tools), {"Read", "Grep", "Glob"})

    def test_failed_or_partial_result_is_an_error(self):
        for output, code in [
            (b"login required", 1),
            (b'{"subtype":"success","result":"partial","permission_denials":[{}]}', 0),
            (b'{"subtype":"success","result":"partial","is_error":true}', 0),
            (b'{"subtype":"success","result":"partial"}', 1),
            (b'{"subtype":"success","result":""}', 0),
        ]:
            with self.subTest(output=output, code=code), self.assertRaises(agent.QoderError):
                agent.parse_result(output, b"", code)

    def test_timeout_terminates_cli(self):
        self.fake_cli("import os, time\nopen('pid', 'w').write(str(os.getpid()))\ntime.sleep(30)\n")
        with patch.object(agent, "TIMEOUT", 1), self.assertRaisesRegex(agent.QoderError, "超过"):
            asyncio.run(agent.delegate("test", cwd=str(self.cwd)))
        with self.assertRaises(ProcessLookupError):
            os.kill(int((self.cwd / "pid").read_text()), 0)


if __name__ == "__main__":
    unittest.main()
