"""Glass palette: a lens that really bends light over the picked option of one-choice groups
(segmented toggles and filter chip rows). Static checks plus the pure map and scale helpers of
dashboard/glass-lens.js run under node."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LENS_JS = ROOT / "dashboard" / "glass-lens.js"
APP_HTML = ROOT / "dashboard" / "app.html"
APP_CSS = ROOT / "dashboard" / "app.css"
SERVER = ROOT / "dashboard" / "server.py"


def _node(expr):
    """Evaluate expr with the module's exports bound to `g`; return its JSON result."""
    script = (
        f"const g = require({json.dumps(str(LENS_JS))});"
        f"process.stdout.write(JSON.stringify({expr}));"
    )
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


class TestLoading(unittest.TestCase):
    def test_page_loads_the_lens_before_the_app(self):
        html = APP_HTML.read_text(encoding="utf-8")
        self.assertIn('<script src="/glass-lens.js"></script>', html)
        self.assertLess(html.index('src="/glass-lens.js"'), html.index('src="/app.js"'))

    def test_server_serves_it_with_a_version(self):
        server = SERVER.read_text(encoding="utf-8")
        self.assertIn('"glass-lens.js"', server)
        self.assertIn('"/glass-lens.js"', server)


class TestFilterRules(unittest.TestCase):
    """Rules that make one engine draw nothing when broken."""

    def setUp(self):
        self.src = LENS_JS.read_text(encoding="utf-8")

    def test_bounding_box_units_and_srgb(self):
        # WebKit draws an element blank when its filter uses userSpaceOnUse primitives.
        self.assertIn('primitiveUnits", "objectBoundingBox"', self.src)
        self.assertNotIn("userSpaceOnUse", self.src)
        # In linearRGB, 128 stops meaning "no bend".
        self.assertIn('"color-interpolation-filters", "sRGB"', self.src)

    def test_filter_holder_is_not_display_none(self):
        self.assertNotIn("display:none", self.src.replace(" ", ""))

    def test_webkit_gets_a_new_filter_id_and_a_decoded_map(self):
        self.assertIn(".decode()", self.src)
        self.assertIn("reissue", self.src)

    def test_only_in_the_glass_palette(self):
        self.assertIn('dataset.palette === "glass"', self.src)
        self.assertIn('attributeFilter: ["data-palette"]', self.src)

    def test_reduced_motion_jumps(self):
        self.assertIn("prefers-reduced-motion: reduce", self.src)

    def test_copy_is_hidden_from_assistive_tech_and_clicks(self):
        self.assertIn('setAttribute("aria-hidden", "true")', self.src)
        self.assertIn("inert", self.src)
        css = APP_CSS.read_text(encoding="utf-8")
        self.assertIn(".gl-copy{", css)
        self.assertIn("pointer-events:none", css[css.index(".gl-copy{"):].split("}")[0])

    def test_focus_ring_stays_above_the_copy(self):
        css = APP_CSS.read_text(encoding="utf-8")
        self.assertIn(".gl-host>button:focus-visible{position:relative;z-index:2}", css)


class TestPickedChipLabel(unittest.TestCase):
    def test_glass_picked_chip_label_is_not_see_through(self):
        # Glass surface is see-through: a label in it reads grey on the black picked chip.
        css = (ROOT / "dashboard" / "palettes.css").read_text(encoding="utf-8")
        self.assertIn(':root[data-palette="glass"] :is(.chip.on, .kchip.k-all.on) '
                      '{ color: var(--ui-color-on-accent); }', css)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TestLensMap(unittest.TestCase):
    """The displacement map: R/G = bend, B = rim light, A = lens coverage."""

    def px(self, x, y, w=60, h=30, **opts):
        o = json.dumps({"width": w, "height": h, "radius": h / 2, "refraction": 6, **opts})
        return _node(f"(() => {{ const m = g.lensMap({o}, 1); const i = ({y} * m.w + {x}) * 4;"
                     f" return Array.from(m.data.slice(i, i + 4)); }})()")

    def test_flat_middle_does_not_bend(self):
        r, gch, _b, a = self.px(30, 15)
        self.assertEqual((r, gch), (128, 128))
        self.assertEqual(a, 255)

    def test_rim_bends_inward(self):
        # Convex lens: near the left rim it samples further right, near the top further down.
        self.assertGreater(self.px(1, 15)[0], 140)
        self.assertLess(self.px(58, 15)[0], 116)
        self.assertGreater(self.px(30, 1, h=30, bezel=0.9)[1], 140)

    def test_rim_is_lit_from_the_upper_left(self):
        upper_left = self.px(8, 3)[2]
        lower_right = self.px(51, 26)[2]
        self.assertGreater(upper_left, lower_right)
        self.assertGreater(upper_left, 128)

    def test_outside_the_rounded_corner_is_empty(self):
        self.assertEqual(self.px(0, 0)[3], 0)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TestBendScale(unittest.TestCase):
    """Each engine converts bounding-box displacement scale differently."""

    def test_per_engine(self):
        blink = _node('g.bendScale("blink", 200, 50, 6)')
        gecko = _node('g.bendScale("gecko", 200, 50, 6)')
        webkit = _node('g.bendScale("webkit", 200, 50, 6)')
        self.assertAlmostEqual(blink["scale"], 12 / 200)
        self.assertAlmostEqual(gecko["scale"], 12 / ((200 ** 2 + 50 ** 2) / 2) ** 0.5)
        self.assertAlmostEqual(webkit["scale"], 12 / 50)
        # WebKit squeezes the map's R by min/w and G by min/h towards 0.5.
        self.assertAlmostEqual(webkit["kx"], 50 / 200)
        self.assertAlmostEqual(webkit["ky"], 1)
        self.assertNotIn("kx", blink)


if __name__ == "__main__":
    unittest.main()
