"""tools/install.sh in a temporary home."""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "arena-7-lighting"


class InstallTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def install(self, home, *arguments, script=ROOT / "tools/install.sh"):
        env = {"PATH": os.environ["PATH"], "HOME": str(home), "XDG_DATA_HOME": str(home / "data")}
        return subprocess.run([script, *arguments], env=env, capture_output=True, text=True)

    def start(self, home, *arguments):
        return subprocess.run([home / ".local/bin" / NAME, *arguments], capture_output=True, text=True, check=True).stdout

    def program(self, path):
        """A stand-in that prints its name and what it was started with."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('#!/bin/sh\necho "$0|$*"\n')
        path.chmod(0o755)
        return path

    def test_install_and_remove(self):
        for name, quote in (("plain", ""), ("with space", '"')):
            with self.subTest(name):
                home = self.folder / name
                done = self.install(home)
                self.assertEqual(done.returncode, 0, done.stderr)
                entry = (home / "data/applications" / f"{NAME}.desktop").read_text()
                recipe = (ROOT / "appimage/recipe" / f"{NAME}.desktop").read_text()
                command = f"{quote}{home}/.local/bin/{NAME}{quote}"
                self.assertEqual(re.findall("^Exec=(.*)$", entry, re.M),
                                 [line.replace(NAME, command, 1) for line in re.findall("^Exec=(.*)$", recipe, re.M)])
                self.assertIn(f"Icon={NAME}\n", entry)
                self.assertTrue((home / f"data/icons/hicolor/256x256/apps/{NAME}.png").is_file())
                self.assertIn("main.py", (home / ".local/bin" / NAME).read_text())
                self.assertEqual(self.install(home, "--remove").returncode, 0)
                self.assertEqual(list(home.rglob(f"*{NAME}*")), [])

    def test_an_appimage_gets_the_arguments(self):
        home = self.folder / "home"
        app = self.program(self.folder / "my downloads/App.AppImage")
        self.assertEqual(self.install(home, app).returncode, 0)
        self.assertEqual(self.start(home, "one", "two"), f"{app}|one two\n")

    def test_a_virtual_environment_in_the_folder_is_used(self):
        home, copy = self.folder / "home", self.folder / "the app"
        shutil.copytree(ROOT / "appimage/recipe", copy / "appimage/recipe")
        (copy / "tools").mkdir()
        script = shutil.copy(ROOT / "tools/install.sh", copy / "tools")
        python = self.program(copy / ".venv/bin/python")
        self.assertEqual(self.install(home, script=script).returncode, 0)
        self.assertEqual(self.start(home, "one"), f"{python}|{copy}/{NAME}-app/main.py one\n")

    def test_a_command_from_elsewhere_is_left_alone(self):
        home = self.folder / "home"
        command = self.program(home / ".local/bin" / NAME)
        before = command.read_text()
        for arguments in ((), ("--remove",)):
            self.assertEqual(self.install(home, *arguments).returncode, 1)
            self.assertEqual(command.read_text(), before)
            self.assertFalse((home / "data").exists())

    def test_a_missing_appimage_changes_nothing(self):
        home = self.folder / "home"
        self.assertNotEqual(self.install(home, self.folder / "missing.AppImage").returncode, 0)
        self.assertFalse(home.exists())

    @unittest.skipUnless(shutil.which("gtk-update-icon-cache"), "needs gtk-update-icon-cache")
    def test_an_icon_cache_is_kept_up_to_date(self):
        """GTK shows a broken picture for an icon that the cache does not list."""
        home = self.folder / "home"
        theme = home / "data/icons/hicolor"
        cache = theme / "icon-theme.cache"
        self.install(home)
        self.assertFalse(cache.exists(), "a cache was made where there was none")
        self.install(home, "--remove")
        # The tool writes no cache for a theme without icons.
        shutil.copy(ROOT / "appimage/recipe" / f"{NAME}.png", theme / "256x256/apps/another-app.png")
        subprocess.run(["gtk-update-icon-cache", "-q", "-f", "-t", theme], check=True)
        self.assertNotIn(NAME.encode(), cache.read_bytes())
        self.install(home)
        self.assertIn(NAME.encode(), cache.read_bytes())
        self.install(home, "--remove")
        self.assertNotIn(NAME.encode(), cache.read_bytes())
        self.assertIn(b"another-app", cache.read_bytes())


if __name__ == "__main__":
    unittest.main()
