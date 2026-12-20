"""owner_steps.py: the clicks that give a bot what it lacks, for the bot to pass on to the owner.

Each text goes into a prompt or a refusal. The links open in chat (dashboard/app.js formatInlineMd
makes a link of a #/settings/ address and of nothing else). The quoted names are the ones on the
screen: tests/test_owner_steps.py checks them against app.js.
"""
_COPY = "Give the owner these steps, with the link exactly as written: "


def bot_page(ws, bot):
    return f"#/settings/projects/{ws}/team/{bot}"


def allow_app(ws, bot):
    """The account is connected; this bot may not use it in this project."""
    return (_COPY + f'1. [Open my settings]({bot_page(ws, bot)}). 2. Under "Apps it may use here" press '
            '"Let it use an account". 3. Pick the account and "Asks before sending", then Save. '
            '4. Tell me "done" and I carry on.')


def raise_app(ws, bot):
    """This bot only reads the account, and the job needs more."""
    return (_COPY + f'1. [Open my settings]({bot_page(ws, bot)}). 2. Under "Apps it may use here" change '
            '"Only reads" to "Asks before sending". 3. Tell me "done" and I carry on.')


def connect_app():
    """No account of the app is connected."""
    return (_COPY + '1. [Open Apps](#/settings/apps) and connect it. 2. On the new account press "Let a bot use this", '
            'pick this project, me and "Asks before sending", then Save. 3. Tell me "done" and I carry on.')


def browser(ws, bot):
    """The bot's browser is off, or only reads."""
    return (_COPY + f'1. [Open my settings]({bot_page(ws, bot)}). 2. Under "Browser" set "It may" to '
            '"Only reads" or "Asks before sending", whichever the job needs. 3. Tell me "done" and I carry on.')
