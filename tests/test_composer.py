"""Chat composer: the + picker, file attach and voice dictation (static source checks)."""
import plistlib
import re
import unittest
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP_JS = ROOT / "dashboard" / "app.js"
APP_HTML = ROOT / "dashboard" / "app.html"
APP_CSS = ROOT / "dashboard" / "app.css"
RES = ROOT / "LeoBot.app" / "Contents"


class Composer(unittest.TestCase):
    def test_no_function_declared_twice_in_one_scope(self):
        # A second `function name` in the same scope silently replaces the first (hoisting):
        # the reaction picker's openPicker once took over the composer's, and the + button died.
        js = APP_JS.read_text(encoding="utf-8")
        for indent in ("", "  "):
            names = re.findall(rf"^{indent}(?:async )?function ([A-Za-z_$][\w$]*)\s*\(", js, re.M)
            dupes = sorted(n for n, c in Counter(names).items() if c > 1)
            self.assertFalse(dupes, f"declared twice at indent {len(indent)}: {dupes}")

    def test_plus_button_opens_the_picker_with_attach(self):
        js = APP_JS.read_text(encoding="utf-8")
        assert "attachBtn.onclick = () => openPicker();" in js
        assert 'slug:"__attach", name:"Attach file…"' in js
        assert "fileInput.click()" in js

    def test_mic_button_hidden_until_speech_is_available(self):
        html = APP_HTML.read_text(encoding="utf-8")
        assert re.search(r'<button[^>]*id="mic-btn"[^>]*\bhidden\b', html)
        assert 'aria-pressed="false"' in html
        js = APP_JS.read_text(encoding="utf-8")
        assert "window.SpeechRecognition || window.webkitSpeechRecognition" in js
        assert "if (Speech) {\n    micBtn.hidden = false;" in js
        assert ".mic-btn.rec" in APP_CSS.read_text(encoding="utf-8")

    def test_dictation_only_fills_the_box_and_stops_on_send(self):
        js = APP_JS.read_text(encoding="utf-8")
        body = js[js.index("async function send(override, extra, sameThread){"):]
        assert body.index("stopDictation(true);") < body.index('input.value = ""')
        assert "if (drop) r.onresult = null;" in js
        assert 'r.lang = navigator.language || "en-US";' in js
        # Typing or opening another thread ends dictation without writing over the box.
        assert 'input.addEventListener("keydown", e => { if (lastRec && !e.isComposing) stopDictation(true); });' in js
        # An error ends dictation without an "end" event in WebKit: the button resets there too.
        err = js[js.index("r.onerror = e => {"):]
        assert err.index("micOff(r);") < err.index("};")
        show = js[js.index("function showChat(msgs){"):]
        assert show.index("stopDictation(true);") < show.index("stream.innerHTML")

    def test_mac_app_grants_only_the_microphone_to_its_own_page(self):
        swift = (RES / "Resources" / "webview.swift").read_text(encoding="utf-8")
        assert "requestMediaCapturePermissionFor origin: WKSecurityOrigin" in swift
        assert "own && frame.isMainFrame && type == .microphone ? .grant : .deny" in swift
        with open(RES / "Info.plist", "rb") as f:
            info = plistlib.load(f)
        # Without these strings macOS kills the app the moment the page asks for the mic.
        assert info.get("NSMicrophoneUsageDescription")
        assert info.get("NSSpeechRecognitionUsageDescription")


if __name__ == "__main__":
    unittest.main()
