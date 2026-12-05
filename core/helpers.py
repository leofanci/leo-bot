"""helpers.py: read-only lookups inside one chat message.

A bot that needs facts before it can answer ends its reply with up to MAX_HELPERS lines
`FIND /<skill>: <sub-question>` (or `FIND: <sub-question>`). Each line becomes one fresh,
read-only session: it reads, searches and answers, and that is all. `/<skill>` goes to the bot
that answers for that skill, anything else stays with the lead. The lead reads the findings in
its follow-up turn and remains the only bot that writes, saves or raises a card.
"""
import re

MAX_HELPERS = 3
MAX_QUESTION = 500  # a question a model wrote is bounded before it becomes a prompt
_FIND_RE = re.compile(r"^[ \t>*_-]*FIND[*_ \t]*(?:/([a-z0-9][a-z0-9-]*))?[*_ \t]*:[ \t]*(.+?)[ \t*_]*$",
                      re.M | re.I)


def extract(text):
    """(text without FIND lines, [(skill or None, question)] per line worth running)."""
    finds = []
    for skill, question in _FIND_RE.findall(text or ""):
        question = question.strip()[:MAX_QUESTION]
        if question:
            finds.append((skill.lower() or None, question))
    return _FIND_RE.sub("", text or "").rstrip(), finds


def known_skills(team):
    """Every skill this team answers for, the switched-off add-ons' own skills included."""
    active = (s for b in team.bots.values() if b.active for s in team.skills_of(b.id))
    return frozenset(active) | team.hidden_skills()


def plan(team, lead, finds, limit=MAX_HELPERS):
    """[(bot_id, skill or None, question)] per helper, in the order asked, at most `limit`.

    A skill this team knows goes to its owner; no skill, or a skill nobody here holds, stays with
    the lead. No dedup and no lead exclusion: one bot may take several questions and may be `lead`.
    """
    known = known_skills(team)
    return [(team.owner(skill) if skill in known else lead, skill, question)
            for skill, question in finds[:limit]]
