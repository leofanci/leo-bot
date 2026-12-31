"""What a bot tells the owner when it lacks access: the exact clicks, and a link chat can open."""
import json
import re
import subprocess
import unittest
from pathlib import Path

from core import owner_steps

ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / "dashboard" / "app.js").read_text(encoding="utf-8")


def chat_html(text):
    fns = "\n".join(re.search(rf"^function {n}\(.*?\n}}\n", APP_JS, re.S | re.M).group(0)
                    for n in ("formatInlineMd", "mdTable", "formatBlocks", "formatChatText"))
    one = "\n".join(re.search(rf"^(?:const|function) {n}\b.*$", APP_JS, re.M).group(0) for n in ("esc", "normalizeDashes"))
    script = f"{one}\n{fns}\nprocess.stdout.write(formatChatText({json.dumps(text)}));"
    return subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout


class Steps(unittest.TestCase):
    def test_each_names_the_page_and_the_buttons_on_it(self):
        page = "(#/settings/projects/acme/team/cos)"
        self.assertIn(page, owner_steps.allow_app("acme", "cos"))
        self.assertIn(page, owner_steps.raise_app("acme", "cos"))
        self.assertIn(page, owner_steps.browser("acme", "cos"))
        self.assertIn("(#/settings/apps)", owner_steps.connect_app())
        # The words are the ones on the screen: a renamed button must rename its step.
        for text in ("Apps it may use here", "Let a bot use this", '<option value="">Off</option>'):
            self.assertIn(text, APP_JS)
        self.assertIn('"Apps it may use here"', owner_steps.allow_app("acme", "cos"))
        self.assertIn('from "Off" to "Asks before sending"', owner_steps.allow_app("acme", "cos"))
        self.assertIn('"Let a bot use this"', owner_steps.connect_app())
        self.assertIn("<h3>Browser</h3>", APP_JS)

    def test_reconnect_names_the_buttons_on_apps(self):
        alone, with_other = owner_steps.reconnect_app("acme"), owner_steps.reconnect_app("acme", others=["acme-2"])
        self.assertIn("(#/settings/apps)", alone)
        self.assertIn('"Reconnect"', alone)
        self.assertIn('"Remove"', with_other)
        self.assertIn('"acme-2"', with_other)
        for text in (">Reconnect</button>", ">Remove</button>", "Lost its login"):
            self.assertIn(text, APP_JS)

    def test_log_in_says_where_the_login_is_made(self):
        here, chrome, server = (owner_steps.log_in(), owner_steps.log_in("my_chrome"),
                                owner_steps.log_in("bot", server=True))
        self.assertIn(f"({owner_steps.BROWSER_SETTINGS})", here)
        for words in ('"Logins"', '"Log in"', '"Done"'):
            self.assertIn(words, here)
        self.assertNotIn('"Log in"', chrome)  # the bot has no login of its own there
        self.assertIn("your Chrome", chrome)
        self.assertIn('"Send to server"', server)
        button = owner_steps.log_in("bot", bot="social")
        self.assertIn("(#/login/social/SITE)", button)
        self.assertNotIn("#/settings", button)
        self.assertEqual(owner_steps.log_in("bot", server=True, bot="social"), server)  # no window on a server
        self.assertEqual(owner_steps.log_in("my_chrome", bot="social"), chrome)
        for text in ("<h3>Logins</h3>", ">Log in</button>", ">Done</button>", ">Send to server</button>"):
            self.assertIn(text, APP_JS)


class ChatLinks(unittest.TestCase):
    def test_a_settings_link_opens(self):
        self.assertIn('<a href="#/settings/projects/acme/team/cos">Open my settings</a>',
                      chat_html("See [Open my settings](#/settings/projects/acme/team/cos)."))

    def test_no_other_link_is_made(self):
        for url in ("https://acme.example", "javascript:alert(1)", "#/project/acme/delete",
                    '#/settings/apps" onclick="x', "//acme.example#/settings/apps"):
            self.assertNotIn("<a ", chat_html(f"[go]({url})"), url)

    def test_a_web_source_reads_as_words_and_site(self):
        html = chat_html("- **Times:** [Acme favours Wednesday](https://www.acme.example/resources/best_time?a=1&b=2), others disagree.")
        self.assertIn('Acme favours Wednesday <span class="md-src">(acme.example)</span>, others disagree.', html)
        self.assertNotIn("https://", html)
        self.assertNotIn("<em>", html)  # underscores inside an address are not italics

    def test_a_table_is_a_table(self):
        html = chat_html("Mix:\n\n| Column | Share |\n|---|---:|\n| Lists | 28% |\n| **Casts** | 7% |\n\nDone.")
        self.assertIn("<thead><tr><th>Column</th><th>Share</th></tr></thead>", html)
        self.assertIn("<tr><td><strong>Casts</strong></td><td>7%</td></tr>", html)
        self.assertNotIn("|", html)
        self.assertIn("<p>Done.</p>", html)
        self.assertNotIn("<table", chat_html("a | b | c"))  # pipes in a sentence stay text

    def test_a_login_line_is_a_button_for_that_bot_and_site(self):
        html = chat_html("[Log in to www.acme.example](#/login/social/www.acme.example): log in, then press Done.")
        self.assertIn('<button type="button" class="btn sm primary chat-login" data-login-bot="social" '
                      'data-login-host="www.acme.example">Log in to www.acme.example</button>', html)
        for bad in ("#/login/social/acme", "#/login/so cial/acme.example", '#/login/social/acme.example" x="',
                    "#/login/../acme.example", "#/login/social/acme.example/a b"):
            self.assertNotIn("<button", chat_html(f"[go]({bad})"), bad)
        path = chat_html("[Log in](#/login/social/www.acme.example/accounts/login/?next=1)")
        self.assertIn('data-login-host="www.acme.example">Log in</button>', path)  # the host only
        self.assertIn('data-login-done="${esc(b.id)}"', APP_JS)  # Settings keeps its own Done
        self.assertIn('"/api/browser/login/done", { ws, bot }', APP_JS)

    def test_steps_right_after_a_sentence_are_a_list(self):
        html = chat_html("I cannot send yet:\n1. Open it\n2. Press Save\nThen tell me.")
        self.assertIn("<ol", html)
        self.assertEqual(html.count("<li>"), 2)
        self.assertIn("<p>Then tell me.</p>", html)


if __name__ == "__main__":
    unittest.main()
