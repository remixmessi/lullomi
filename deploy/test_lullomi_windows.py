"""Windows 原生入口离线测试。只操作临时副本与合成进程。"""

import os
import runpy
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == "nt", "需要 Windows CMD")
class WindowsLauncherTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="露洛米 测试 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root / "var/native"
        (self.root / "deploy").mkdir()
        for name in ("lullomi.cmd", "deploy/native.py", "deploy/config.conf.example"):
            shutil.copyfile(ROOT / name, self.root / name)

    def cmd(self, *args, code=0):
        result = sp.run(
            ["cmd.exe", "/d", "/c", self.root / "lullomi.cmd", *args],
            cwd=self.root.parent,
            check=False,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
            creationflags=sp.CREATE_NO_WINDOW,
        )
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_arguments(self):
        for arg in ("help", "-h", "--help"):
            self.assertIn("config.conf", self.cmd(arg))
        for args in ((), ("unknown",), ("start", "extra"), ("help", "extra")):
            self.assertIn("用法", self.cmd(*args, code=2))
        self.assertFalse(self.state.exists())

    def test_missing_config(self):
        self.assertIn("database.url", self.cmd("start", code=1))
        self.assertEqual(
            (self.root / "config.conf").read_text(encoding="utf-8"),
            (ROOT / "deploy/config.conf.example").read_text(encoding="utf-8"),
        )
        self.assertFalse((self.state / "current").exists())

    def test_exclusive_control(self):
        import msvcrt

        self.state.mkdir(parents=True)
        with (self.state / "control.lock").open("a") as lock:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            self.assertIn("另一个启停操作", self.cmd("stop", code=1))
        self.cmd("stop")

    def test_stop_checks_identity_and_signals_worker(self):
        native = runpy.run_path(str(self.root / "deploy/native.py"))
        self.state.mkdir(parents=True)
        worker = (
            "import signal, sys, time\n"
            "signal.signal(signal.SIGINT, lambda *_: sys.exit(0))\n"
            "print('ready', flush=True)\n"
            "time.sleep(30)\n"
        )
        with sp.Popen(
            [sys.executable, "-I", "-c", worker],
            stdout=sp.PIPE,
            creationflags=sp.CREATE_NO_WINDOW,
        ) as proc:
            try:
                self.assertEqual(proc.stdout.readline().strip(), b"ready")
                pid = self.state / "worker.pid"
                marker = self.state / "worker.identity"
                pid.write_text(str(proc.pid))
                marker.write_text("expired")
                self.cmd("stop")
                self.assertIsNone(proc.poll())
                self.assertFalse(pid.exists())
                pid.write_text(str(proc.pid))
                marker.write_text(native["identity"](proc.pid, "worker"))
                self.cmd("stop")
                self.assertEqual(proc.wait(timeout=3), 0)
                self.assertFalse(pid.exists() or marker.exists())
                self.cmd("stop")
            finally:
                if proc.poll() is None:
                    proc.kill()


if __name__ == "__main__":
    unittest.main()
