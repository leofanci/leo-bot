"""owner_steps.py: the clicks that give a bot what it lacks, for the bot to pass on to the owner.

Each text goes into a prompt or a refusal. The links open in chat (dashboard/app.js formatInlineMd
makes a link of a #/settings/ address and of nothing else). The quoted names are the ones on the
screen: tests/test_owner_steps.py checks them against app.js.
"""
_COPY = "Give the owner these steps, with the link exactly as written: "
BROWSER_SETTINGS = "#/settings/browser"


def bot_page(ws, bot):
    return f"#/settings/projects/{ws}/team/{bot}"


def allow_app(ws, bot):
    """The account is connected; this bot may not use it in this project."""
    return (_COPY + f'1. [Open my settings]({bot_page(ws, bot)}). 2. Under "Apps it may use here" change '
            'the account from "Off" to "Asks before sending". 3. Tell me "done" and I carry on.')


def raise_app(ws, bot):
    """This bot only reads the account, and the job needs more."""
    return (_COPY + f'1. [Open my settings]({bot_page(ws, bot)}). 2. Under "Apps it may use here" change '
            '"Only reads" to "Asks before sending". 3. Tell me "done" and I carry on.')


def connect_app():
    """No account of the app is connected."""
    return (_COPY + '1. [Open Apps](#/settings/apps) and connect it. 2. On the new account press "Let a bot use this", '
            'pick this project, me and "Asks before sending", then Save. 3. Tell me "done" and I carry on.')


def reconnect_app(label, others=()):
    """An account lost its login: only the owner can log in again. `others`: labels of this
    bot's other accounts of the same app, which still work."""
    if others:
        return (f'You can go on with {", ".join(f'"{o}"' for o in others)}. Tell the owner, once: in '
                f'[Apps](#/settings/apps), "{label}" shows "Lost its login": press "Remove" if it is no longer '
                'used, or "Reconnect" to log in again.')
    return (_COPY + f'1. [Open Apps](#/settings/apps). 2. On "{label}" press "Reconnect" and log in again. '
            'Every bot keeps the access it had. 3. Tell me "done" and I carry on.')


def browser(ws, bot):
    """The bot's browser is off, or only reads."""
    return (_COPY + f'1. [Open my settings]({bot_page(ws, bot)}). 2. Under "Browser" set "It may" to '
            '"Only reads" or "Asks before sending", whichever the job needs. 3. Tell me "done" and I carry on.')


def log_in(mode="bot", server=False, bot=None):
    """A site the bot browses shows it logged out. `server`: Leo Bot runs on a server, where no
    login window can open. `bot`: this bot's id, for a Log in button in chat (dashboard/app.js
    formatInlineMd makes one of a #/login/<bot>/<host> address); without it, the settings steps."""
    if mode == "my_chrome":
        return 'Give the owner these steps: 1. Log in to the site in your Chrome. 2. Tell me "done" and I carry on.'
    if server:
        return ("Give the owner these steps: 1. On your computer's Leo Bot open Settings, Browser. 2. Under \"Logins\", "
                'on my row, type the site\'s login page and press "Log in". 3. Log in in the window that opens, press '
                '"Done", then "Send to server". 4. Tell me "done" and I carry on.')
    if bot:
        return ('Give the owner this line, with the site\'s host (say www.example.com) for SITE: '
                f'"[Log in to SITE](#/login/{bot}/SITE): log in in the window that opens, then press Done." '
                "Done tells you to carry on.")
    return (_COPY + f'1. [Open Browser settings]({BROWSER_SETTINGS}). 2. Under "Logins" pick this project and, on my '
            'row, type the site\'s login page and press "Log in". 3. Log in in the window that opens, then press "Done" '
            'in settings. 4. Tell me "done" and I carry on.')
