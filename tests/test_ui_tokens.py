import unittest
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = ROOT / "dashboard"


def _relative_luminance(hex_color: str) -> float:
    channels = [int(hex_color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast_ratio(foreground: str, background: str) -> float:
    lighter, darker = sorted((_relative_luminance(foreground), _relative_luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def _tokens():
    return (DASHBOARD / "ui-tokens.css").read_text(encoding="utf-8")


def _palettes():
    return (DASHBOARD / "palettes.css").read_text(encoding="utf-8")


class UiTokens(unittest.TestCase):
    """Design token and stylesheet checks."""


    def test_ui_tokens_load_before_component_css(self):
        html = (DASHBOARD / "app.html").read_text(encoding="utf-8")
        assert html.index('/ui-tokens.css') < html.index('/app.css')

    def test_ui_tokens_are_canonical_source(self):
        tokens = (DASHBOARD / "ui-tokens.css").read_text(encoding="utf-8")
        app_css = (DASHBOARD / "app.css").read_text(encoding="utf-8")

        required = (
            "--ui-color-canvas:",
            "--ui-type-body:",
            "--ui-space-2:",
            "--ui-radius-card:",
            "--ui-control-default:",
            "--ui-shell-nav:",
            "--canvas-w:",
            "--ui-header-height:",
            "--ui-motion-fast:",
        )
        assert all(token in tokens for token in required)
        assert ":root" not in app_css
        assert ".app{--chat-w:" not in app_css
        assert "grid-template-columns:250px" not in app_css

    def test_all_css_custom_properties_resolve(self):
        styles = "\n".join(
            (DASHBOARD / name).read_text(encoding="utf-8")
            for name in ("ui-tokens.css", "palettes.css", "app.css")
        )
        definitions = set(re.findall(r"(--[\w-]+)\s*:", styles))
        uses = set(re.findall(r"var\((--[\w-]+)", styles))
        assert uses <= definitions

    def test_canvas_js_reads_css_tokens(self):
        js = (DASHBOARD / "app.js").read_text(encoding="utf-8")
        assert 'cssPx("--canvas-w"' in js
        assert 'cssPx("--ui-breakpoint-canvas-overlay", 860)' in js

    def test_responsive_breakpoints(self):
        css = (DASHBOARD / "app.css").read_text(encoding="utf-8")
        assert "@media (max-width:1280px)" in css   # canvas shares the row and gives up width first
        assert "@media (max-width:860px)" in css    # sidebar becomes drawer, canvas floats over the chat

    def test_canvas_shares_the_row_until_phone_width(self):
        css = (DASHBOARD / "app.css").read_text(encoding="utf-8").replace(" ", "")
        wide = css.split("@media(max-width:1280px){", 1)[1].split("}\n}", 1)[0]
        assert "position:fixed" not in wide  # the chat is never covered on a desktop window
        assert "minmax(var(--ui-shell-assistant-min),1fr)minmax(0,var(--canvas-w))" in wide
        phone = css.split("@media(max-width:860px){", 1)[1]
        assert ".right-col{position:fixed;" in phone
        assert "--ui-breakpoint-canvas-overlay:860px" in _tokens().replace(" ", "")

    def test_css_debt_removed(self):
        css = (DASHBOARD / "app.css").read_text(encoding="utf-8")
        assert css.count("!important") <= 4
        assert "#fff" not in css.lower() and "#ffffff" not in css.lower()
        assert "translateX(2px)" not in css
        assert "border-radius:999px;padding:" not in css.replace(" ", "")  # no pill buttons

    def test_sidebar_sections_renamed(self):
        js = (DASHBOARD / "app.js").read_text(encoding="utf-8")
        assert 'section("teammates", "Teammates"' in js and "Direct messages" not in js

    def test_server_serves_token_asset(self):
        server = (DASHBOARD / "server.py").read_text(encoding="utf-8")
        assert '"ui-tokens.css"' in server
        assert '"/ui-tokens.css"' in server

    def test_functional_text_colors_meet_wcag_aa(self):
        tokens = (DASHBOARD / "ui-tokens.css").read_text(encoding="utf-8")

        def value(name: str) -> str:
            match = re.search(rf"{re.escape(name)}:\s*(#[0-9A-Fa-f]{{6}})", tokens)
            assert match, name
            return match.group(1)

        for name in (
            "--ui-color-text",
            "--ui-color-text-secondary",
            "--ui-color-accent",
            "--ui-color-danger",
        ):
            assert _contrast_ratio(value(name), "#FFFFFF") >= 4.5
        assert _contrast_ratio(value("--ui-color-text-muted"), value("--ui-color-canvas")) >= 4.5

    def test_semantic_colors_meet_wcag_aa_on_tinted_backgrounds(self):
        tokens = (DASHBOARD / "ui-tokens.css").read_text(encoding="utf-8")

        def hex_value(name: str) -> str:
            match = re.search(rf"{re.escape(name)}:\s*(#[0-9A-Fa-f]{{6}})", tokens)
            assert match, name
            return match.group(1)

        def composited_soft(name: str) -> str:
            match = re.search(rf"{re.escape(name)}:\s*rgba\((\d+),\s*(\d+),\s*(\d+),\s*([.\d]+)\)", tokens)
            assert match, name
            red, green, blue = (int(match.group(index)) for index in (1, 2, 3))
            alpha = float(match.group(4))
            mixed = [round(channel * alpha + 255 * (1 - alpha)) for channel in (red, green, blue)]
            return "#" + "".join(f"{channel:02X}" for channel in mixed)

        pairs = (
            ("--ui-color-warning", "--ui-color-warning-soft"),
            ("--ui-color-success", "--ui-color-success-soft"),
            ("--ui-kind-activity", "--ui-kind-activity-soft"),
            ("--ui-kind-experiment", "--ui-kind-experiment-soft"),
            ("--ui-kind-milestone", "--ui-kind-milestone-soft"),
            ("--ui-kind-feature", "--ui-kind-feature-soft"),
        )
        for foreground, background in pairs:
            assert _contrast_ratio(hex_value(foreground), composited_soft(background)) >= 4.5

    def test_calendar_events_have_non_color_and_keyboard_cues(self):
        app_js = (DASHBOARD / "app.js").read_text(encoding="utf-8")
        assert 'role="button" tabindex="0"' in app_js
        assert 'aria-label="${esc(label)}"' in app_js
        assert 'class="ev-mark"' in app_js
        assert 'e.key==="Enter"||e.key===" "' in app_js

    def test_terminal_theme_reads_canonical_tokens(self):
        app_js = (DASHBOARD / "app.js").read_text(encoding="utf-8")
        app_css = (DASHBOARD / "app.css").read_text(encoding="utf-8")
        assert 'cssValue("--ui-font-mono"' in app_js
        assert 'cssPx("--ui-terminal-font-size"' in app_js
        assert 'cssValue("--ui-color-terminal"' in app_js
        assert "background:#1e1e28" not in app_css
        assert "background:#241F1B" not in app_css

    def test_filter_chips_use_pointer_appropriate_targets(self):
        app_css = (DASHBOARD / "app.css").read_text(encoding="utf-8")
        assert ".chip,.kchip{min-height:var(--ui-control-dense)" in app_css
        assert ".chip,.kchip{min-width:var(--ui-control-touch);min-height:var(--ui-control-touch)}" in app_css

    def test_logo_is_wired_into_dashboard_shell(self):
        logo = DASHBOARD / "logo.svg"
        html = (DASHBOARD / "app.html").read_text(encoding="utf-8")
        app_js = (DASHBOARD / "app.js").read_text(encoding="utf-8")
        server = (DASHBOARD / "server.py").read_text(encoding="utf-8")

        assert logo.read_text(encoding="utf-8").startswith("<svg")
        assert '<link rel="icon" href="/logo.svg" type="image/svg+xml">' in html
        assert '(w?.id === "hq" ? "/logo.svg" : null)' in app_js  # HQ's default workspace logo
        assert 'class="mark" src="${esc(wsLogoUrl(w))}"' in app_js
        assert '"/logo.svg"' in server
        assert '"image/svg+xml"' in server

    def test_logo_is_the_embedded_app_icon(self):
        logo = (DASHBOARD / "logo.svg").read_text(encoding="utf-8")
        assert "data:image/png;base64," in logo  # the landing-page icon, embedded
        assert "kernel-bg" not in logo  # old kernel mark gone

    def test_graphite_palette_light(self):
        t = _palettes()
        for decl in ("--ui-color-rail: #17181C", "--ui-color-rail-deep: #0F1013",
                     "--ui-color-accent: #4F46E5", "--ui-color-canvas: #F4F4F6",
                     "--ui-color-surface: #FFFFFF", "--ui-color-text: #1B1D22"):
            assert decl.replace(" ", "") in t.replace(" ", "")

    def test_dark_mode_blocks_exist_and_redefine_accent(self):
        t = _tokens()
        assert '@media (prefers-color-scheme:dark)' in t.replace(": ", ":")
        assert ':root:not([data-theme="light"])' in t
        assert ':root[data-theme="dark"]' in t
        assert _palettes().replace(" ", "").count("--ui-color-accent:#8B8CF8") == 2  # Graphite dark, both blocks

    def test_harbor_is_the_default_palette(self):
        t = _tokens().replace(" ", "")
        root = t[t.index(":root{"):t.index("}", t.index(":root{"))]
        for decl in ("--ui-color-canvas:#EADCC0", "--ui-color-surface:#FBF6EC", "--ui-color-rail:#0A3F63",
                     "--ui-color-accent:#0A3F63", '--ui-font-sans:"BricolageGrotesque"'):
            assert decl in root, decl

    def test_harbor_text_meets_wcag_aa(self):
        light = {"text": "#0A3F63", "text-secondary": "#2D5878", "text-muted": "#4A6377"}
        for name, color in light.items():
            assert f"--ui-color-{name}: {color};" in _tokens(), name
            for ground in ("#FBF6EC", "#EADCC0", "#F6EFE0"):  # surface, canvas, surface-subtle
                assert _contrast_ratio(color, ground) >= 4.5, (name, ground)
        for color in ("#F3EEE3", "#C9D6DF", "#93AABB"):  # dark text, secondary, muted
            for ground in ("#062236", "#0A2D47", "#0D3452"):  # dark canvas, surface, surface-subtle
                assert _contrast_ratio(color, ground) >= 4.5, (color, ground)

    def test_palette_applies_before_first_paint(self):
        html = (DASHBOARD / "app.html").read_text(encoding="utf-8")
        server = (DASHBOARD / "server.py").read_text(encoding="utf-8")
        js = (DASHBOARD / "app.js").read_text(encoding="utf-8")
        palette = (DASHBOARD / "palette.js").read_text(encoding="utf-8")
        assert html.index('src="/palette.js"') < html.index('/ui-tokens.css')
        assert '"palette.js"' in server and '"/palette.js"' in server
        assert '"leobot-palette"' in palette
        assert 'id="gen-palette"' in js and "LEOBOT_PALETTES.map(" in js
        assert html.index('/ui-tokens.css') < html.index('/palettes.css') < html.index('/app.css')
        assert '"palettes.css"' in server and '"/palettes.css"' in server

    def test_every_palette_is_listed_and_complete(self):
        palette_js = (DASHBOARD / "palette.js").read_text(encoding="utf-8")
        listed = re.findall(r'\["([a-z0-9-]+)", "[^"]+"\]', palette_js)
        assert listed[0] == "harbor", listed  # the default, in ui-tokens.css
        css = re.sub(r"/\*.*?\*/", "", (DASHBOARD / "palettes.css").read_text(encoding="utf-8"), flags=re.S)
        tokens = re.sub(r"/\*.*?\*/", "", _tokens(), flags=re.S)

        def body(text, selector):
            start = text.index(selector + " {") + len(selector) + 2
            return text[start:text.index("}", start)]

        def colors(block):
            return set(re.findall(r"(--ui-color-[\w-]+)\s*:", block))

        light_needed = colors(body(tokens, ":root"))
        dark_needed = colors(body(tokens, ':root[data-theme="dark"]'))
        in_css = set(re.findall(r':root\[data-palette="([a-z0-9-]+)"\]', css))
        assert in_css == set(listed[1:]), (in_css, listed)
        for pid in listed[1:]:
            sel = f':root[data-palette="{pid}"]'
            assert not light_needed - colors(body(css, sel)), (pid, "light", sorted(light_needed - colors(body(css, sel))))
            for dark in (f'{sel}:not([data-theme="light"])', f'{sel}[data-theme="dark"]'):
                assert not dark_needed - colors(body(css, dark)), (pid, dark, sorted(dark_needed - colors(body(css, dark))))

    def _palette_block(self, selector):
        css = re.sub(r"/\*.*?\*/", "", _palettes(), flags=re.S)
        start = css.index(selector + " {") + len(selector) + 2
        block = css[start:css.index("}", start)]
        return dict(re.findall(r"(--ui-color-[\w-]+)\s*:\s*([^;]+);", block))

    def test_new_palettes_text_meets_wcag_aa(self):
        for pid in ("grove", "clay"):
            for sel in (f':root[data-palette="{pid}"]', f':root[data-palette="{pid}"][data-theme="dark"]'):
                c = self._palette_block(sel)
                for text in ("text", "text-secondary", "text-muted", "accent"):
                    for ground in ("canvas", "surface", "surface-subtle"):
                        fg, bg = c[f"--ui-color-{text}"], c[f"--ui-color-{ground}"]
                        assert _contrast_ratio(fg, bg) >= 4.5, (sel, text, ground)

    def test_glass_palette_has_no_accent_hue(self):
        def gray(value):
            nums = re.findall(r"[0-9A-Fa-f]{2}", value[1:]) if value.startswith("#") else None
            rgb = [int(n, 16) for n in nums] if nums else [int(n) for n in re.findall(r"\d+", value)[:3]]
            return max(rgb) - min(rgb) <= 8
        for sel in (':root[data-palette="glass"]', ':root[data-palette="glass"][data-theme="dark"]'):
            c = self._palette_block(sel)
            assert c["--ui-color-accent"] == c["--ui-color-text"], sel
            for name in ("accent-hover", "accent-soft", "accent-line", "on-accent", "focus", "signal"):
                assert gray(c[f"--ui-color-{name}"]), (sel, name)

    def test_glass_palette_frosts_panes(self):
        css = _palettes().replace(" ", "")
        assert ':root[data-palette="glass"]body{' in css
        assert "backdrop-filter:blur(" in css and "-webkit-backdrop-filter:blur(" in css

    def test_glass_paints_its_own_backdrop_everywhere(self):
        # Never the desktop: windows behind the app would tint it.
        css = _palettes().replace(" ", "").replace("\n", "")
        assert "data-shell" not in css
        assert ':root[data-palette="glass"]body{background:var(--ui-glass-backdrop);' in css

    def test_glass_panes_have_no_white_fill(self):
        css = _palettes().replace(" ", "").replace("\n", "")
        rule = css.split(':root[data-palette="glass"].app>:is(.panel,.right-col){', 1)[1].split("}", 1)[0]
        assert "background:transparent;" in rule
        for sel in (':root[data-palette="glass"]', ':root[data-palette="glass"][data-theme="dark"]'):
            c = self._palette_block(sel)
            for name in ("canvas", "rail", "rail-deep"):
                assert c[f"--ui-color-{name}"].replace(" ", "").endswith(",0)"), (sel, name)

    def test_glass_panes_float_with_an_edge(self):
        css = _palettes().replace(" ", "").replace("\n", "")
        assert ':root[data-palette="glass"].app>:is(.panel,.right-col){border-radius:var(--ui-radius-panel);' in css
        rule = css.split(':root[data-palette="glass"].app>:is(.panel,.right-col){', 1)[1].split("}", 1)[0]
        assert "box-shadow:inset01px0rgba(255,255,255," in rule

    def test_glass_light_panes_are_mostly_see_through(self):
        c = self._palette_block(':root[data-palette="glass"]')
        for name, most in (("canvas", .25), ("surface", .5), ("rail", .2)):
            alpha = float(re.findall(r"[\d.]+", c[f"--ui-color-{name}"])[3])
            assert alpha <= most, (name, alpha)

    def test_compact_type_and_radius_scale(self):
        t = _tokens().replace(" ", "")
        for decl in ("--ui-type-body:14px", "--ui-radius-card:14px", "--ui-radius-control:8px",
                     "--ui-control-default:28px", "--ws-bar-w:56px", "--canvas-w:540px"):
            assert decl in t

    def test_people_and_bots_share_one_avatar_shape(self):
        css = (DASHBOARD / "app.css").read_text(encoding="utf-8")
        rule = re.search(r"^\.av\{([^}]+)\}", css, re.M)
        assert rule and "border-radius:var(--ui-radius-avatar)" in rule[1]
        assert ".av.bot{border-radius" not in css
        assert "--ui-radius-avatar: 30%;" in _tokens()

    def test_lamp_is_set_and_readable_in_every_palette(self):
        # The lamp marks live work and things waiting on you: its ink must read on its soft fill and
        # on the surface, and the text on a lamp fill (badge, send) must read on the lamp.
        blocks = {"harbor": self._token_block(":root {")}
        for pid in ("graphite", "grove", "clay", "glass"):
            blocks[pid] = self._palette_block(f':root[data-palette="{pid}"]')
        for pid, c in blocks.items():
            lamp, soft, ink, on = (c[f"--ui-color-{n}"] for n in ("lamp", "lamp-soft", "lamp-ink", "on-lamp"))
            surface = c["--ui-color-surface"]
            if soft.startswith("#"):
                assert _contrast_ratio(ink, soft) >= 4.5, (pid, "ink on soft")
            if surface.startswith("#"):
                assert _contrast_ratio(ink, surface) >= 4.5, (pid, "ink on surface")
            assert _contrast_ratio(on, lamp) >= 4.5, (pid, "on-lamp on lamp")

    def _token_block(self, opener):
        css = re.sub(r"/\*.*?\*/", "", _tokens(), flags=re.S)
        start = css.index(opener) + len(opener)
        return dict(re.findall(r"(--ui-color-[\w-]+)\s*:\s*([^;]+);", css[start:css.index("}", start)]))

    def test_multiline_settings_use_bounded_corners(self):
        css = (DASHBOARD / "app.css").read_text(encoding="utf-8")
        for selector, radius in ((".mem-box", "card"), (".eng-chip", "small")):
            rule = re.search(rf"^{re.escape(selector)}\s*\{{([^}}]+)\}}", css, re.M)
            assert rule is not None, selector
            self.assertIn(f"border-radius:var(--ui-radius-{radius})", rule[1].replace(" ", ""))

    def test_no_green_or_rust_left(self):
        t = _tokens().upper()
        for banned in ("#10302A", "#1F6F5C", "#B54A2B", "#F3F2EF"):
            assert banned not in t

    def test_vendor_serves_woff2_as_font(self):
        server = (DASHBOARD / "server.py").read_text(encoding="utf-8")
        assert '"font/woff2"' in server

    def test_fonts_are_vendored(self):
        fonts = DASHBOARD / "vendor" / "fonts"
        for name in ("bricolage-grotesque.woff2", "instrument-sans-400.woff2", "instrument-sans-600.woff2",
                     "newsreader-600.woff2", "jetbrains-mono-500.woff2", "OFL.txt"):
            assert (fonts / name).is_file(), name

    def test_sprite_and_no_glyph_icons_in_shell(self):
        html = (DASHBOARD / "app.html").read_text(encoding="utf-8")
        js = (DASHBOARD / "app.js").read_text(encoding="utf-8")
        assert '<symbol id="i-inbox"' in html
        for glyph in ("✔", "☰", "◆", "▦", "▣", "⊕", "📄", "⚗", "📘", "🗓"):
            assert glyph not in html and glyph not in js, glyph

    def test_no_hardcoded_colors_in_rendered_markup(self):
        js = (DASHBOARD / "app.js").read_text(encoding="utf-8")
        styles = re.findall(r'style="([^"]*)"', js)
        colored = [s for s in styles if re.search(r"#[0-9A-Fa-f]{3,6}\b|rgba?\(", s)]
        assert colored == [], colored[:5]

    def test_workspace_logo_fills_its_tile(self):
        # No global button reset: without padding:0 the browser's default button
        # padding shrinks the logo and the dark rail shows around it.
        css = (DASHBOARD / "app.css").read_text(encoding="utf-8")
        assert ".ws-btn.has-logo,.ws-btn.ws-mark{padding:0;overflow:hidden}" in css
        assert ".ws-btn img{width:100%;height:100%" in css


if __name__ == "__main__":
    unittest.main()
