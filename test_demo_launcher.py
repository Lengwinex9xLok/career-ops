import json
import os
import shutil
import subprocess
import sys
import threading
import unittest
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import demo


class OldDemo(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.path == "/api/evidence-demo" else 404)
        self.end_headers()
        self.wfile.write(json.dumps("career-ops-evidence-years-v1").encode())

    def log_message(self, *args):
        pass


class DemoLauncherTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows double-click launcher")
    def test_windows_setup_retries_and_reuses_local_environment(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / "Career Ops fixture"
            root.mkdir()
            for name in ("Start-Career-Demo.cmd", "start_workbench.ps1"):
                shutil.copyfile(Path(__file__).with_name(name), root/name)
            (root/"demo.py").write_text(
                "import json, sys\nprint(json.dumps([sys.prefix, *sys.argv[1:]]))\n", encoding="utf-8")
            requirements = root/"requirements.txt"
            requirements.write_text("career-ops-fictional-missing-package==1\n", encoding="ascii")
            env = dict(os.environ, PIP_NO_INDEX="1", PIP_CONFIG_FILE=os.devnull, PIP_FIND_LINKS="")
            def launch():
                return subprocess.run(["cmd.exe", "/d", "/c", "Start-Career-Demo.cmd"], cwd=root,
                                      env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT, timeout=90)
            local = root/".career-venv"
            stamp = local/"requirements.sha256"
            failed = launch()
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn(b"Dependency setup failed", failed.stdout)
            self.assertFalse(stamp.exists())

            # Supply the PDF import locally so this failure/retry test can run offline.
            requirements.write_text("", encoding="ascii")
            (local/"Lib/site-packages/fitz.py").write_text("from builtins import open\n", encoding="ascii")
            retried = launch()
            self.assertEqual(retried.returncode, 0, retried.stdout)
            prefix, *args = json.loads(retried.stdout.splitlines()[-1])
            self.assertTrue(local.samefile(prefix))
            self.assertEqual(args, ["--port", "8766", "--open"])
            installed = stamp.stat().st_mtime_ns
            reopened = launch()
            self.assertEqual(reopened.returncode, 0, reopened.stdout)
            self.assertNotIn(b"Installing Career Ops dependencies", reopened.stdout)
            self.assertEqual(json.loads(reopened.stdout.splitlines()[-1]), [prefix, *args])
            self.assertEqual(stamp.stat().st_mtime_ns, installed)

    def ports(self, primary_handler, fallback_handler=None):
        # Reserve a consecutive pair on loopback without touching anyone's running demo.
        for _ in range(20):
            pair = ExitStack()
            primary = pair.enter_context(demo.EvidenceDemoServer(("127.0.0.1", 0), primary_handler))
            port = primary.server_port
            try:
                backup = pair.enter_context(demo.EvidenceDemoServer(
                    ("127.0.0.1", port + 1), fallback_handler or demo.Handler))
            except (OSError, OverflowError):
                pair.close()
                continue
            self.addCleanup(pair.close)
            if not fallback_handler:
                backup.server_close()
            return primary, backup
        self.fail("Could not reserve adjacent test ports")

    def serve(self, server):
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def check_launch(self, primary_port, expected_port, fresh):
        args = ["demo.py", "--evidence-demo", "--open", "--port", str(primary_port)]
        with patch.object(sys, "argv", args), patch.object(demo.webbrowser, "open") as opened, \
             patch.object(demo.EvidenceDemoServer, "serve_forever") as start_loop:
            demo.main()
        opened.assert_called_once_with(f"http://127.0.0.1:{expected_port}")
        self.assertEqual(start_loop.call_count, int(fresh))

    def test_current_demo_is_reused(self):
        current, _ = self.ports(demo.Handler)
        self.serve(current)
        self.check_launch(current.server_port, current.server_port, fresh=False)

    def test_workbench_skips_foreign_service_and_reuses_only_current_version(self):
        old, backup=self.ports(OldDemo)
        ports=(old.server_port,backup.server_port)
        backup.server_close()
        self.serve(old)
        version=demo.workbench_version()
        port, current=demo.acquire_server(ports,demo.WorkbenchServer,version)
        self.assertEqual(port,ports[1])
        self.addCleanup(current.server_close)
        self.serve(current)
        self.assertEqual(demo.acquire_server(ports,demo.WorkbenchServer,version),(port,None))
        self.assertFalse(demo.running_evidence_demo(port,version))

    def test_old_demo_on_primary_starts_current_on_fallback(self):
        old, backup = self.ports(OldDemo)
        self.serve(old)
        self.check_launch(old.server_port, backup.server_port, fresh=True)

    def test_current_fallback_is_reused_after_primary_is_freed(self):
        primary, current = self.ports(OldDemo, demo.Handler)
        primary.server_close()
        self.serve(current)
        self.check_launch(primary.server_port, current.server_port, fresh=False)

    def test_running_demo_keeps_its_startup_version_after_files_change(self):
        files = ("demo.py", "resume_evidence.py", "career.py", "web/index.html", "web/app.js", "web/style.css")
        for changed in files:
            with self.subTest(changed=changed), TemporaryDirectory() as folder, \
                 patch.object(demo, "ROOT", Path(folder)):
                (demo.ROOT / "web").mkdir()
                for name in demo.EVIDENCE_DEMO_FILES:
                    (demo.ROOT / name).write_bytes(b"fictional revision A")
                original, backup = self.ports(demo.Handler)
                self.serve(original)
                (demo.ROOT / changed).write_bytes(b"fictional revision B")
                self.check_launch(original.server_port, backup.server_port, fresh=True)
