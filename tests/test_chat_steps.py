"""Chat steps card and approval cards (static checks, plus stepView run in node)."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / "dashboard" / "app.js").read_text(encoding="utf-8")
APP_CSS = (ROOT / "dashboard" / "app.css").read_text(encoding="utf-8")
APP_HTML = (ROOT / "dashboard" / "app.html").read_text(encoding="utf-8")


def _step_views(names):
    start = APP_JS.index("function stepView(name){")
    end = APP_JS.index("\n}\n", start) + 3
    script = APP_JS[start:end] + f"\nconsole.log(JSON.stringify({json.dumps(names)}.map(stepView)));"
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


class StepsCard(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_tool_names_read_as_plain_steps(self):
        got = _step_views(["Bash", "Read", "Edit", "WebSearch", "WebFetch", "Grep", "Task",
                           "TodoWrite", "mcp__gmail__send_email", "shell", "SomethingNew"])
        labels = [g["label"] for g in got]
        assert labels == ["Ran a command", "Read a file", "Edited a file", "Searched the web", "Opened a page",
                          "Searched files", "Asked a helper", "Updated its plan", "Used gmail", "Ran a command",
                          "SomethingNew"], labels
        assert got[8]["code"] == "send_email" and got[8]["ic"] == "link"
        assert got[-1]["ic"] == "zap"  # an unknown tool keeps its own name

    def test_every_step_icon_is_in_the_sprite(self):
        start = APP_JS.index("function stepView(name){")
        body = APP_JS[start:APP_JS.index("\n}\n", start)]
        import re
        icons = set(re.findall(r'"(terminal|search|globe|doc|compose|users|list-check|link|zap)"', body))
        for name in icons | {"check", "clock", "chevron"}:
            assert f'<symbol id="i-{name}"' in APP_HTML, name

    def test_card_is_open_while_working_and_folds_when_done(self):
        assert 'stepEl = document.createElement("details");' in APP_JS
        assert "stepEl.open = true;" in APP_JS
        fin = APP_JS[APP_JS.index("function finalizeSteps(){"):]
        assert fin.index("clearInterval(stepTimer)") < fin.index("stepEl.open = false; paintSteps(true);")
        assert "Worked through ${count} step" in APP_JS
        assert "tool-summary" not in APP_JS  # the old one-line counter is gone

    def test_current_step_is_lit_and_still_without_motion(self):
        assert ".steps li.now .step-ic{border-color:var(--ui-color-lamp)" in APP_CSS
        assert "*{transition:none!important;animation:none!important}" in APP_CSS


class ApprovalCards(unittest.TestCase):
    def test_card_has_head_body_and_answers_in_a_footer(self):
        body = APP_JS[APP_JS.index("async function renderApprovals(){"):]
        body = body[:body.index("let outside = [];")]
        assert body.index('class="ap-head"') < body.index('class="ap-body"') < body.index('class="ap-foot"')
        foot = body[body.rindex('class="ap-foot"'):]
        assert foot.index("data-ap-ok") < foot.index("data-ap-go") < foot.index("data-ap-no")
        assert 'AP_KIND[a.kind] || "save"' in body

    def test_composer_tools_sit_under_the_text(self):
        box = APP_HTML[APP_HTML.index('<div class="ibox">'):APP_HTML.index("</aside>", APP_HTML.index('<div class="ibox">'))]
        assert box.index('id="chat-input"') < box.index('class="ibox-tools"') < box.index('id="attach-btn"') < box.index('id="chat-send"')
        assert "↵ send · ⇧↵ new line" in box
        assert 'e.key === "Enter" && !e.shiftKey' in APP_JS  # what the hint promises


if __name__ == "__main__":
    unittest.main()
