import copy
import unittest

from crewkit.crew import crewspec, schema
from crewkit.machine import new

SPEC = new.example("deskcrew", "desk")


def problems(change):
    spec = copy.deepcopy(SPEC)
    change(spec)
    return crewspec.check(spec)


class CrewSpec(unittest.TestCase):
    def test_the_example_is_complete_and_generates_a_config_that_holds_the_schema(self):
        self.assertEqual(crewspec.check(SPEC), [])
        self.assertEqual(schema.check(crewspec.config(SPEC)), [])

    def test_the_lead_holds_every_capability_and_alone_holds_each_approval(self):
        caps = crewspec.capabilities(SPEC)
        self.assertTrue(all("lead" in c["roles"] for c in caps.values()))
        self.assertEqual(caps["approve_send"]["roles"], ["lead"])
        self.assertEqual(caps["approve_send"]["claude_code"]["ask"], ["mcp__claude_ai_Gmail__create_draft"])
        self.assertEqual(caps["mail"]["claude_code"]["tools"], ["mcp__claude_ai_Gmail__create_draft"])

    def test_a_capabilitys_requires_reaches_tools_yaml_and_is_checked(self):
        spec = copy.deepcopy(SPEC)
        spec["capabilities"]["browse"] = {"summary": "Browse.", "tools": ["mcp__claude-in-chrome__navigate"],
                                          "requires": {"browser": "claude-in-chrome"}}
        self.assertEqual(crewspec.check(spec), [])
        self.assertEqual(crewspec.capabilities(spec)["browse"]["requires"], {"browser": "claude-in-chrome"})
        self.assertEqual(schema.check(crewspec.config(spec)), [])
        spec["capabilities"]["browse"]["requires"] = {"browser": "firefox"}
        self.assertIn("capabilities.browse.requires.browser: `firefox` is not a browser agent (claude-in-chrome)",
                      crewspec.check(spec))

    def test_a_flow_declares_the_tools_its_role_holds(self):
        text = crewspec.skill_files(SPEC)["skills/desk/flows/research.md"]
        self.assertIn("**Tools:** `Read`, `Grep`, `Glob`, `Write`, `Edit`, `WebSearch`, `WebFetch`", text)

    def test_the_spec_must_agree_with_itself(self):
        self.assertIn("roles.writer.flows: `publish` is not under flows",
                      problems(lambda s: s["roles"]["writer"]["flows"].append("publish")))
        self.assertIn("flows.review: no role runs it; add it to a role's flows",
                      problems(lambda s: s["roles"]["reviewer"].update(flows=[])))
        self.assertIn("flows.draft: run by writer, reviewer; one role runs each flow",
                      problems(lambda s: s["roles"]["reviewer"]["flows"].append("draft")))
        self.assertIn("roles.writer.capabilities: `phone` is not under capabilities or connections",
                      problems(lambda s: s["roles"]["writer"]["capabilities"].append("phone")))
        self.assertIn("roles.lead: the Lead is this session and is added for you; name the subagent roles",
                      problems(lambda s: s["roles"].update(lead=dict(s["roles"]["writer"]))))
        self.assertIn("schedules[0].cron: five fields, minute hour day month weekday",
                      problems(lambda s: s["schedules"][0].update(cron="weekly")))
        self.assertIn("connections.mail: an mcp connection names its server and the tools it uses",
                      problems(lambda s: s["connections"]["mail"].pop("server")))
        self.assertIn("approvals.send.rules: `send it` is not a permission rule (Tool, Tool(pattern) or mcp__server__tool)",
                      problems(lambda s: s["approvals"]["send"]["rules"].append("send it")))
