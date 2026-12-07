"""Tests for metric-x. Standard library only:

    python3 -m unittest discover -s tests -v
"""

import os
import subprocess
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SCRIPT = os.path.join(ROOT, "metric_x.py")
sys.path.insert(0, ROOT)

import metric_x  # noqa: E402
from mx_core import Buf  # noqa: E402
from mx_themes import THEMES  # noqa: E402


def cli(*args, cols=120, rows=40):
    """Run metric-x in a child process with a fixed terminal size."""
    env = dict(os.environ, COLUMNS=str(cols), LINES=str(rows))
    env.pop("PYTHONIOENCODING", None)
    env.pop("PYTHONUTF8", None)
    return subprocess.run([sys.executable, SCRIPT] + list(args), env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=60)


class CliTest(unittest.TestCase):
    def test_list_names_every_preset(self):
        res = cli("--list")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout.decode("utf-8")
        for t in THEMES:
            self.assertIn(t.id, out)

    def test_every_preset_renders(self):
        for t in THEMES:
            with self.subTest(theme=t.id):
                res = cli("--frames", "30", "--theme", t.id, "--seed", "7")
                self.assertEqual(res.returncode, 0, res.stderr)
                # Redirected output is UTF-8 on every platform, Windows too.
                out = res.stdout.decode("utf-8")
                self.assertIn(t.name, out)
                self.assertIn("╭", out)

    def test_small_terminal_renders(self):
        res = cli("--frames", "10", "--seed", "3", cols=60, rows=20)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_same_seed_same_frame(self):
        a = cli("--frames", "40", "--theme", "abyss", "--seed", "41337")
        b = cli("--frames", "40", "--theme", "abyss", "--seed", "41337")
        self.assertEqual(a.stdout, b.stdout)


class RenderTest(unittest.TestCase):
    def test_diff_of_unchanged_frame_is_empty(self):
        buf = Buf(20, 4)
        buf.text(0, 0, "hello")
        self.assertEqual(buf.render(buf.snapshot()), "")

    def test_diff_only_rewrites_the_change(self):
        buf = Buf(20, 4)
        buf.text(0, 0, "hello")
        prev = buf.snapshot()
        buf.put(10, 2, "x")
        out = buf.render(prev)
        self.assertIn("\x1b[3;11H", out)
        self.assertNotIn("hello", out)


class WindowsKeysTest(unittest.TestCase):
    """console_keys runs on Windows only, but it's plain logic: feed it a
    fake key queue."""

    def drain(self, queue):
        q = list(queue)
        return metric_x.console_keys(lambda: bool(q), lambda: q.pop(0))

    def test_plain_keys(self):
        self.assertEqual(self.drain("q r+"), "q r+")

    def test_arrow_and_function_keys_are_dropped(self):
        # up arrow, F1, then q
        self.assertEqual(self.drain(["\xe0", "H", "\x00", ";", "q"]), "q")

    def test_empty_queue(self):
        self.assertEqual(self.drain([]), "")


class ConsoleModeTest(unittest.TestCase):
    def test_enters_and_exits(self):
        # Under a test runner stdout is redirected, so on Windows this takes
        # the "not a console" path; on Linux and macOS it does nothing.
        with metric_x.ConsoleMode() as console:
            self.assertTrue(console.ok)


@unittest.skipIf(metric_x.WINDOWS, "pseudo-terminals are POSIX-only")
class InteractiveTest(unittest.TestCase):
    """The real frame loop, in a pseudo-terminal: draw, resize, quit."""

    def test_draw_resize_quit(self):
        import fcntl
        import pty
        import select
        import signal
        import struct
        import termios

        def set_size(fd, cols, rows):
            fcntl.ioctl(fd, termios.TIOCSWINSZ,
                        struct.pack("HHHH", rows, cols, 0, 0))

        master, slave = pty.openpty()
        set_size(slave, 120, 40)
        env = {k: v for k, v in os.environ.items()
               if k not in ("COLUMNS", "LINES")}
        proc = subprocess.Popen(
            [sys.executable, SCRIPT, "--theme", "quant", "--seed", "7"],
            stdin=slave, stdout=slave, stderr=subprocess.PIPE, env=env)
        os.close(slave)
        seen = bytearray()

        def pump(secs, until=None):
            end = time.monotonic() + secs
            while time.monotonic() < end:
                if until is not None and until in seen:
                    return True
                if proc.poll() is not None and not select.select(
                        [master], [], [], 0)[0]:
                    break
                if select.select([master], [], [], 0.05)[0]:
                    try:
                        chunk = os.read(master, 65536)
                    except OSError:  # Linux: EIO once the child has gone
                        break
                    if not chunk:    # macOS: EOF
                        break
                    seen.extend(chunk)
            return until is not None and until in seen

        try:
            self.assertTrue(pump(10, b"PARALLAX CAPITAL"),
                            "no frame drawn")
            self.assertIn(b"\x1b[?1049h", seen)  # alternate screen

            mark = len(seen)
            set_size(master, 150, 50)
            proc.send_signal(signal.SIGWINCH)
            pump(1.5)
            self.assertIn(b"\x1b[50;", bytes(seen[mark:]),
                          "layout didn't grow to 50 rows")

            os.write(master, b"q")
            pump(5)
            self.assertEqual(proc.wait(timeout=5), 0)
            self.assertIn(b"\x1b[?1049l", seen)  # back to the main screen
            self.assertIn(b"replay: metric-x --theme quant --seed 7",
                          proc.stderr.read())
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            proc.stderr.close()
            os.close(master)


if __name__ == "__main__":
    unittest.main()
