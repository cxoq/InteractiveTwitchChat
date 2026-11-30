"""AI agent plan parsing and conversion to Blockly workspaces."""

from __future__ import annotations

import unittest

from itc.studio.agent import (agent_prompt, parse_agent_reply,
                              plan_to_workspace)


class PlanConversionTest(unittest.TestCase):

    def test_command_rule(self):
        workspace = plan_to_workspace({"rules": [{
            "name": "Hello",
            "when": {"type": "cond_command",
                     "fields": {"COMMAND": "hello", "WHO": "everyone"}},
            "do": [{"type": "act_reply", "fields": {"TEXT": "Hi {name}"}}],
        }]})
        blocks = workspace["blocks"]["blocks"]
        self.assertEqual(len(blocks), 1)
        rule = blocks[0]
        self.assertEqual(rule["type"], "itc_rule")
        self.assertEqual(rule["fields"]["NAME"], "Hello")
        condition = rule["inputs"]["CONDITION"]["block"]
        self.assertEqual(condition["type"], "cond_command")
        self.assertEqual(condition["fields"]["COMMAND"], "hello")
        action = rule["inputs"]["DO"]["block"]
        self.assertEqual(action["type"], "act_reply")
        self.assertEqual(action["fields"]["TEXT"], "Hi {name}")

    def test_action_chain_and_if(self):
        workspace = plan_to_workspace({"rules": [{
            "name": "Chain",
            "when": {"type": "cond_always"},
            "do": [
                {"type": "act_reply", "fields": {"TEXT": "one"}},
                {"type": "act_if",
                 "condition": {"type": "cond_random", "fields": {"PERCENT": 30}},
                 "do": [{"type": "act_reply", "fields": {"TEXT": "yes"}}],
                 "else": [{"type": "act_send_chat",
                           "fields": {"TEXT": "two"}}]},
            ],
        }]})
        first = workspace["blocks"]["blocks"][0]["inputs"]["DO"]["block"]
        self.assertEqual(first["type"], "act_reply")
        second = first["next"]["block"]
        self.assertEqual(second["type"], "act_if")
        self.assertEqual(second["inputs"]["CONDITION"]["block"]["type"],
                         "cond_random")
        self.assertEqual(second["inputs"]["ELSE"]["block"]["type"],
                         "act_send_chat")

    def test_unknown_blocks_are_dropped(self):
        workspace = plan_to_workspace({"rules": [{
            "name": "Bad",
            "when": {"type": "cond_always"},
            "do": [{"type": "act_not_a_block"}],
        }]})
        self.assertEqual(workspace, {})

    def test_random_branches_carry_percentages(self):
        workspace = plan_to_workspace({"rules": [{
            "name": "Luck",
            "when": {"type": "cond_always"},
            "do": [{
                "type": "act_random_branch",
                "branches": [
                    {"percent": 70, "do": [{"type": "act_reply",
                                            "fields": {"TEXT": "yes"}}]},
                    {"percent": 30, "do": [{"type": "act_reply",
                                            "fields": {"TEXT": "no"}}]},
                ],
            }],
        }]})
        block = workspace["blocks"]["blocks"][0]["inputs"]["DO"]["block"]
        self.assertEqual(block["type"], "act_random_branch")
        self.assertEqual(block["extraState"], {"branchCount": 2})
        self.assertEqual(block["fields"]["PCT0"], 70.0)
        self.assertEqual(block["fields"]["PCT1"], 30.0)


class ReplyParsingTest(unittest.TestCase):

    def test_plain_json(self):
        data = parse_agent_reply('{"reply": "ok", "code": "x"}')
        self.assertEqual(data["reply"], "ok")

    def test_fenced_json(self):
        data = parse_agent_reply('```json\n{"reply": "ok"}\n```')
        self.assertEqual(data["reply"], "ok")

    def test_surrounded_by_text(self):
        data = parse_agent_reply('Sure: {"reply": "ok"} hope it helps')
        self.assertEqual(data["reply"], "ok")

    def test_junk(self):
        self.assertEqual(parse_agent_reply("no json here"), {})

    def test_prompt_lists_blocks(self):
        prompt = agent_prompt("make a greeting")
        self.assertIn("cond_command", prompt)
        self.assertIn("act_reply", prompt)
        self.assertIn("make a greeting", prompt)


if __name__ == "__main__":
    unittest.main()
