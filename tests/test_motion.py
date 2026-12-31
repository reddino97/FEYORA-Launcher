import re
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "static"


class MotionTests(unittest.TestCase):
    """motion.js decora app.js per nome: una rinomina spegnerebbe l'animazione in silenzio."""

    def setUp(self):
        self.app = (STATIC / "app.js").read_text(encoding="utf-8")
        self.motion = (STATIC / "motion.js").read_text(encoding="utf-8")
        self.page = (STATIC / "index.html").read_text(encoding="utf-8")

    def test_every_decorated_function_exists(self):
        names = set(re.findall(r"decorate\('(\w+)'", self.motion)) | {"navigateHome", "navigateModal"}
        self.assertGreater(len(names), 12)
        for name in names:
            self.assertRegex(self.app, rf"(?m)^(async )?function {name}\(", name)

    def test_game_tiles_do_not_bounce(self):
        self.assertNotIn("'settle'", self.motion)
        for name in ("press", "bump"):
            body = self.motion.split(f"function {name}(")[1].split("\n  }")[0]
            self.assertLess(body.index("if (steady(el)) return;"), body.index("BOUNCE"), name)

    def test_tiles_never_arrive_one_after_another(self):
        self.assertNotRegex(self.motion, r"enter\((card|row|tile|shelf),")
        self.assertNotIn("owned-order", self.app)

    def test_motion_is_loaded_after_the_application(self):
        self.assertLess(self.page.index("/static/app.js"), self.page.index("/static/motion.js"))
        self.assertIn("/static/motion.css", self.page)


if __name__ == "__main__":
    unittest.main()
