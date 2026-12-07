"""plans.py: a bot's drafted PLAN block, cut out of its reply and parsed with the step-line parser."""
import unittest
from unittest import mock

from core import plans, workflows

BLOCK = ("PLAN: Pricing change\nbrief: Move acme to 29 per month for new customers from March.\n"
         "1. bot: research | output: three rival prices with sources | gate: no\n"
         "2. skill: launch-plan | bot: gtm | output: the plan | gate: approval | checker: product")


class Extract(unittest.TestCase):
    def test_extract_cuts_block_and_keeps_text(self):
        clean, block = plans.extract("Here is why.\n\n" + BLOCK + "\n")
        self.assertEqual(clean, "Here is why.")
        self.assertTrue(block.startswith("PLAN: Pricing change"))

    def test_extract_keeps_text_after_block(self):
        clean, block = plans.extract("Why.\n" + BLOCK + "\n\nAfter the plan.")
        self.assertEqual(clean, "Why.\n\nAfter the plan.")
        self.assertEqual(len(block.splitlines()), 4)

    def test_extract_fenced_and_bold(self):
        clean, block = plans.extract("Why.\n```\n**PLAN:** Pricing change\n" + BLOCK.split("\n", 1)[1] + "\n```")
        self.assertEqual(clean, "Why.")
        self.assertIsNotNone(block)
        self.assertEqual(plans.parse(block).name, "Pricing change")

    def test_extract_none(self):
        self.assertEqual(plans.extract("plain answer"), ("plain answer", None))
        self.assertEqual(plans.extract(""), ("", None))

    def test_only_first_block_counts_every_block_cut(self):
        second = BLOCK.replace("Pricing change", "Other")
        clean, block = plans.extract("A.\n" + BLOCK + "\n\n" + second)
        self.assertEqual(clean, "A.")
        self.assertIn("Pricing change", block)
        self.assertNotIn("Other", block)

    def test_fences_of_other_blocks_survive(self):
        text = "```py\nx=1\n```\n" + BLOCK + "\n```js\ny=2\n```"
        clean, block = plans.extract(text)
        self.assertEqual(clean, "```py\nx=1\n```\n```js\ny=2\n```")
        self.assertIsNotNone(block)

    def test_heading_form(self):
        clean, block = plans.extract("Why.\n### PLAN: Pricing change\n" + BLOCK.split("\n", 1)[1])
        self.assertEqual(clean, "Why.")
        self.assertEqual(plans.parse(block).name, "Pricing change")


class Parse(unittest.TestCase):
    def test_parse_plan(self):
        wf = plans.parse(plans.extract(BLOCK)[1])
        self.assertTrue(wf.plan)
        self.assertEqual(wf.name, "Pricing change")
        self.assertEqual(wf.description, "Move acme to 29 per month for new customers from March.")
        self.assertEqual(wf.body, "")
        self.assertEqual(wf.steps[0].skill, "")
        self.assertEqual(wf.steps[1].checker, "product")
        self.assertEqual(len(wf.lines), 2)
        self.assertTrue(wf.lines[0].startswith("bot: research"))

    def test_brief_prefix_case_insensitive_and_capped(self):
        wf = plans.parse("PLAN: T\nBrief: " + "x" * (plans.BRIEF_MAX + 50) + "\n1. bot: gtm | output: y")
        self.assertEqual(len(wf.description), plans.BRIEF_MAX)

    def test_title_capped(self):
        wf = plans.parse("PLAN: " + "t" * 200 + "\nbrief: b\n1. bot: gtm | output: y")
        self.assertEqual(len(wf.name), 80)

    def test_parse_errors(self):
        for block, why in (("PLAN:\nbrief: x\n1. bot: gtm | output: y", "no title"),
                           ("PLAN: T\n1. bot: gtm | output: y", "no brief"),
                           ("PLAN: T\nbrief: x", "the Steps list is empty"),
                           ("PLAN: T\nbrief: x\n1. bot: gtm | output: y | checker: gtm", "checker must be a different bot"),
                           ("PLAN: T\nbrief: x\n1. skill: nope-skill | bot: gtm | output: y", "unknown skill"),
                           ("PLAN: T\nbrief: x\n1. skill: idea-to-experiment | bot: gtm | output: y", "is a workflow")):
            with self.subTest(why), self.assertRaises(ValueError) as e:
                plans.parse(block)
            self.assertIn(why, str(e.exception))


class ConsultFix(unittest.TestCase):
    """A drafted plan whose consult names the step's maker or checker drops them, as a self-checker
    is corrected, instead of refusing the whole plan. A workflow file is still refused."""

    def parse(self, block):
        with mock.patch.object(plans, "self_checker_fix", return_value=lambda bot: None):
            return plans.parse(block, team=object())

    def test_maker_and_checker_dropped_from_consult(self):
        wf = self.parse("PLAN: T\nbrief: b\n"
                        "1. bot: gtm | output: a | consult: gtm, cmo, product | checker: product")
        step = wf.steps[0]
        self.assertEqual((step.consult, step.checker), (("cmo",), "product"))
        self.assertEqual(step.fixed_consult, "consult without @gtm, @product")
        self.assertIn("consult: cmo", wf.lines[0])
        again = workflows.parse_lines(list(wf.lines), need_skill=False)[0]
        self.assertEqual(again.consult, ("cmo",))
        from dashboard import workflow_turns
        self.assertIn("consult without @gtm, @product", workflow_turns.plan_fixes(wf)[0])

    def test_debate_dropped_when_no_consultant_is_left(self):
        wf = self.parse("PLAN: T\nbrief: b\n1. bot: gtm | output: a | consult: gtm | debate: 1")
        step = wf.steps[0]
        self.assertEqual((step.consult, step.debate), ((), 0))
        self.assertTrue(step.fixed_consult.endswith(", no debate"))
        again = workflows.parse_lines(list(wf.lines), need_skill=False)[0]
        self.assertEqual((again.consult, again.debate), ((), 0))

    def test_workflow_file_still_refused(self):
        with self.assertRaises(ValueError) as e:
            workflows.parse_lines(["bot: gtm | output: a | consult: gtm"], need_skill=False)
        self.assertIn("consult must name bots other than the maker and the checker", str(e.exception))


class Lean(unittest.TestCase):
    """A drafted plan is trimmed: a checker only on the last or a gated step, and a bot's
    back-to-back steps run as one turn. Each costs a turn, and the stored lines keep the trim."""

    def again(self, wf):
        return workflows.parse_lines(list(wf.lines), need_skill=False)

    def test_checker_kept_only_on_last_and_gated_steps(self):
        wf = plans.parse("PLAN: T\nbrief: b\n"
                         "1. bot: research | output: a | checker: cmo\n"
                         "2. bot: gtm | output: b | gate: approval | checker: product\n"
                         "3. bot: cmo | output: c | checker: product\n"
                         "4. bot: product | output: d | checker: cmo")
        self.assertEqual([s.checker for s in wf.steps], [None, "product", None, "cmo"])
        self.assertEqual([s.lean for s in wf.steps], [plans.LEAN_CHECK, "", plans.LEAN_CHECK, ""])
        self.assertIn("checker: none", wf.lines[0])
        self.assertEqual([s.checker for s in self.again(wf)], [None, "product", None, "cmo"])

    def test_same_bot_back_to_back_steps_merge(self):
        wf = plans.parse("PLAN: T\nbrief: b\n"
                         "1. bot: research | output: rival prices | checker: cmo\n"
                         "2. bot: research | output: a price range\n"
                         "3. bot: gtm | output: the plan | checker: product")
        self.assertEqual(len(wf.steps), 2)
        self.assertEqual(wf.steps[0].bot, "research")
        self.assertEqual(wf.steps[0].output, "rival prices, then a price range")
        self.assertIsNone(wf.steps[0].checker)
        self.assertEqual(wf.steps[0].lean, plans.LEAN_MERGED)
        self.assertEqual(len(wf.lines), 2)
        self.assertEqual([(s.bot, s.output) for s in self.again(wf)],
                         [("research", "rival prices, then a price range"), ("gtm", "the plan")])

    def test_merge_keeps_the_later_steps_gate_and_checker(self):
        wf = plans.parse("PLAN: T\nbrief: b\n"
                         "1. bot: gtm | output: a\n"
                         "2. bot: gtm | output: b | gate: approval | checker: product")
        self.assertEqual(len(wf.steps), 1)
        self.assertEqual((wf.steps[0].gate, wf.steps[0].checker), (True, "product"))

    def test_no_merge_across_gate_skill_or_advice(self):
        for steps in ("1. bot: gtm | output: a | gate: approval\n2. bot: gtm | output: b",
                      "1. skill: launch-plan | bot: gtm | output: a\n2. bot: gtm | output: b",
                      "1. bot: gtm | output: a | consult: cmo\n2. bot: gtm | output: b",
                      "1. bot: gtm | output: a\n2. bot: gtm | output: b | team: yes",
                      "1. bot: gtm | output: a\n2. bot: cmo | output: b\n3. bot: gtm | output: c"):
            with self.subTest(steps):
                wf = plans.parse("PLAN: T\nbrief: b\n" + steps)
                self.assertEqual(len(wf.steps), len(steps.splitlines()))

    def test_no_merge_when_an_output_names_a_step_number(self):
        wf = plans.parse("PLAN: T\nbrief: b\n1. bot: research | output: a\n2. bot: research | output: b\n"
                         "3. bot: gtm | output: the plan, built on steps 1 and 2 | checker: product")
        self.assertEqual(len(wf.steps), 3)

    def test_lean_plan_is_marked_on_the_card(self):
        from dashboard import workflow_turns
        wf = plans.parse("PLAN: T\nbrief: b\n1. bot: research | output: a | checker: cmo\n"
                         "2. bot: research | output: b\n3. bot: gtm | output: c | checker: product")
        self.assertEqual(workflow_turns.plan_fixes(wf), [plans.LEAN_MERGED, ""])


if __name__ == "__main__":
    unittest.main()
