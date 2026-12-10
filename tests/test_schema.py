import copy
import tempfile
import unittest
from pathlib import Path

import yaml

from crewkit.crew import schema

GOOD = {
    "agents": {"lead": {"role": "Lead", "goal": "g", "backstory": "b", "tier": "deep"},
               "scout": {"role": "Scout", "goal": "g", "backstory": "b", "tier": "light"}},
    "tasks": {"survey": {"description": "d", "expected_output": "o", "agent": "scout"}},
    "crew": {"process": "hierarchical", "manager": "lead",
             "roles": {"lead": {"knowledge": ["rules"]},
                       "scout": {"claude_code": {"description": "Scouts.", "flows": ["scout"], "parallel": {"max": 2, "split": "by board"}}}}},
    "tools": {"capabilities": {"read": {"roles": ["lead", "scout"], "summary": "Read.",
                                        "claude_code": {"tools": ["Read", "mcp__claude-in-chrome__*"], "allow": ["Bash(git log *)"]}}},
              "never": {"claude_code": {"deny": ["Bash(rm -rf *)", "mcp__mail"]}, "subagents": ["Bash(git commit *)"],
                        "guarded": {"repo-create": {"description": "d", "rules": ["Bash(gh repo create *)"]}}}},
    "models": {"tiers": {"deep": "", "light": ""}, "providers": {"anthropic": {"deep": "opus", "light": "haiku"}},
               "runtimes": {"claude_code": {"provider": "anthropic"}}},
    "layout": {"paths": {"facts": "facts.yaml"}, "map": {"state/": {"holds": "What is true now."}}},
}


def broken(change):
    config = copy.deepcopy(GOOD)
    change(config)
    return schema.check(config)


class Schema(unittest.TestCase):
    def test_a_config_that_holds_the_contract_has_no_problems(self):
        self.assertEqual(schema.check(GOOD), [])

    def test_each_file_must_be_there_and_parse(self):
        self.assertEqual(broken(lambda c: c.pop("models")), ["models.yaml: missing"])
        with tempfile.TemporaryDirectory() as d:
            for name, data in GOOD.items():
                (Path(d) / f"{name}.yaml").write_text(yaml.safe_dump(data))
            self.assertEqual(schema.check(schema.load(Path(d))), [])
            (Path(d) / "crew.yaml").write_text("roles: [unclosed\n")
            self.assertTrue(schema.check(schema.load(Path(d)))[0].startswith("crew.yaml: does not parse"))

    def test_the_files_must_agree_on_roles_tiers_and_providers(self):
        self.assertIn("agents.yaml: scout: `huge`: anthropic has no huge model; name one under models.yaml providers.anthropic.huge",
                      broken(lambda c: c["agents"]["scout"].update(tier="huge")))
        self.assertIn("tasks.yaml: survey: agent `nobody` is not in agents.yaml",
                      broken(lambda c: c["tasks"]["survey"].update(agent="nobody")))
        self.assertIn("crew.yaml: roles.ghost: not in agents.yaml",
                      broken(lambda c: c["crew"]["roles"].update(ghost={})))
        self.assertIn("tools.yaml: capabilities.read.roles: `ghost` is not in agents.yaml",
                      broken(lambda c: c["tools"]["capabilities"]["read"]["roles"].append("ghost")))
        self.assertIn("models.yaml: runtimes.claude_code.provider `other` is not under providers",
                      broken(lambda c: c["models"]["runtimes"]["claude_code"].update(provider="other")))
        self.assertIn("crew.yaml: a hierarchical process names its `manager`",
                      broken(lambda c: c["crew"].pop("manager")))

    def test_shapes_rules_and_required_keys(self):
        self.assertIn("agents.yaml: lead: missing `goal`", broken(lambda c: c["agents"]["lead"].pop("goal")))
        self.assertIn("crew.yaml: roles.scout.claude_code.parallel.max: expected a whole number of 1 or more",
                      broken(lambda c: c["crew"]["roles"]["scout"]["claude_code"]["parallel"].update(max=0)))
        self.assertIn("tools.yaml: never.claude_code.deny: `git push` is not a permission rule "
                      "(Tool, Tool(pattern) or mcp__server__tool)",
                      broken(lambda c: c["tools"]["never"]["claude_code"]["deny"].append("git push")))
        self.assertIn("tools.yaml: capabilities.read.outbound: expected true or false",
                      broken(lambda c: c["tools"]["capabilities"]["read"].update(outbound="yes")))
        need = lambda v: (lambda c: c["tools"]["capabilities"]["read"].update(requires=v))
        self.assertEqual(broken(need({"browser": "claude-in-chrome"})), [])
        self.assertIn("tools.yaml: capabilities.read.requires: expected a mapping", broken(need("browser")))
        self.assertIn("tools.yaml: capabilities.read.requires.browser: `none` is not a browser agent (claude-in-chrome)",
                      broken(need({"browser": "none"})))
        self.assertIn("tools.yaml: capabilities.read.requires.phone: not a record a capability can require (browser)",
                      broken(need({"phone": "x"})))
        self.assertIn("layout.yaml: map: `state/` says nothing under `holds`",
                      broken(lambda c: c["layout"]["map"]["state/"].pop("holds")))
