"""Theme test: a fixture .colors file through the vendored resolver — KDE scheme -> roles ->
css_variables (--primary equals the fixture). XDG_CONFIG_HOME override only; the machine's
real Noctalia/qt6ct config is never read. Step 4 check, ported to unittest.
"""

import os
import re
import sys
import unittest
from unittest.mock import patch

from host_support import HOST_DIR

if str(HOST_DIR) not in sys.path:
    sys.path.insert(0, str(HOST_DIR))

import kde  # noqa: E402
import noctalia_theme  # noqa: E402

FIXTURE = """[ColorScheme]
Name=Arena Test Fixture

[Colors:Window]
BackgroundNormal=17,23,42,255
ForegroundNormal=230,224,233,255

[Colors:Selection]
BackgroundNormal=120,200,140,255
ForegroundNormal=51,45,60,255

[Colors:View]
BackgroundNormal=25,23,28,255
ForegroundLink=100,180,255,255
"""


class ThemeTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        temp = tempfile.TemporaryDirectory(prefix="arena-theme-")
        self.addCleanup(temp.cleanup)
        self.tmp = temp.name
        self.colors = os.path.join(self.tmp, "fixture.colors")
        with open(self.colors, "w", encoding="utf-8") as fh:
            fh.write(FIXTURE)
        # load_roles finds the scheme through qt6ct's config, itself under XDG_CONFIG_HOME.
        os.makedirs(os.path.join(self.tmp, "qt6ct"))
        with open(os.path.join(self.tmp, "qt6ct", "qt6ct.conf"), "w", encoding="utf-8") as fh:
            fh.write("[Appearance]\ncustom_palette=false\ncolor_scheme_path=%s\n" % self.colors)
        patcher = patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_read_scheme_and_roles(self):
        raw = kde.read_scheme(self.colors)
        self.assertEqual(raw[("Colors:Window", "BackgroundNormal")], (17, 23, 42))
        roles = noctalia_theme.palette_from_kde_scheme(self.colors)
        self.assertEqual(roles["surface"], "#11172a")
        self.assertEqual(roles["primary"], "#78c88c")

    def test_css_variables_primary_equals_fixture(self):
        roles = noctalia_theme.fill_roles(noctalia_theme.palette_from_kde_scheme(self.colors))
        css = noctalia_theme.css_variables(roles, {"font_family": None, "radius_scale": 1.0})
        match = re.search(r"--primary:\s*(#[0-9a-f]{6});", css)
        self.assertIsNotNone(match, css)
        self.assertEqual(match.group(1), "#78c88c")

    def test_load_roles_end_to_end_qt6ct(self):
        roles, source = noctalia_theme.load_roles()
        self.assertEqual(source, "qt6ct")
        self.assertEqual(roles["surface"], "#11172a")
        self.assertEqual(roles["primary"], "#78c88c")


if __name__ == "__main__":
    unittest.main()
