"""guard.background: a Bash call whose work can outlive it is refused, with the bounded shape named."""
import unittest

from crewkit import guard

# The line a soak subagent ran on 2026-11-30: a detached sampler and a nohup docker run, neither bounded.
INCIDENT = ("( while true; do echo $(date) >> mem-run2.txt; sleep 20; done ) & echo $! > memloop2.pid; "
            "nohup docker run --rm img sh /src/run2.sh > run2.log 2>&1 &")
SAMPLER = ("timeout 2h sh -c 'cargo test > run.log 2>&1 & W=$!; while kill -0 $W 2>/dev/null; "
           "do ps -o rss= -p $W >> mem.txt; sleep 20; done; wait $W'")


def why(command, background=False, tool="Bash"):
    return guard.background({"tool_name": tool, "tool_input": {"command": command, "run_in_background": background}})


class Refused(unittest.TestCase):
    def assert_refused(self, command, background=False, says=""):
        reason = why(command, background)
        self.assertIsNotNone(reason, command)
        self.assertIn(says, reason)
        self.assertTrue(reason.endswith(guard.BACKGROUND_SHAPE), reason)

    def test_the_incident_line_is_refused_in_the_background_and_the_foreground(self):
        self.assert_refused(INCIDENT, True, "`while true`")
        self.assert_refused(INCIDENT, False, "`while true`")

    def test_each_detach_is_refused(self):
        self.assert_refused("nohup x &", says="`nohup`")
        self.assert_refused("setsid x", says="`setsid`")
        self.assert_refused("x & disown", says="no later `wait`")
        self.assert_refused("disown -a", says="`disown`")
        self.assert_refused("sh -c 'srv &'", says="no later `wait`")
        self.assert_refused("bash -lc 'nohup y'", says="`nohup`")
        self.assert_refused("srv &", says="no later `wait`")
        self.assert_refused("(srv)& echo started", says="no later `wait`")

    def test_each_unbounded_wait_is_refused(self):
        for command, says in (("while :; do x; done", "`while :`"), ("until false; do x; done", "`until false`"),
                              ("sleep infinity", "`sleep infinity`"), ("tail -F log", "`tail -f`"),
                              ("tail -n 5 --follow=name log", "`tail -f`"), ("yes > /dev/null", "`yes`")):
            self.assert_refused(command, says=says)

    def test_a_background_call_needs_a_timeout_head(self):
        self.assert_refused("cargo test", True, "must start with `timeout <duration>`")
        self.assert_refused("cd x && timeout 1h cargo test", True, "must start with `timeout <duration>`")
        self.assert_refused("timeout 0 cargo test", True, "must start with `timeout <duration>`")
        self.assert_refused("timeout 1h tail -f log", True, "`tail -f`")

    def test_a_command_that_does_not_parse_is_refused(self):
        self.assert_refused("echo 'unbalanced", says="does not parse")


class Allowed(unittest.TestCase):
    def test_bounded_and_foreground_shapes_pass(self):
        for command, background in (
                ("a && b", False), ("cmd > f 2>&1", False), ("cmd &> f", False), ("echo 'x & y'", False),
                ("timeout 2h cargo test", True), (SAMPLER, True), ("X=1 timeout -k 10s 45m make", True),
                ("gtimeout --signal=KILL 90 make", True),
                ("srv & W=$!; curl localhost; kill $W; wait $W", False),
                ("while read l; do echo $l; done < f", False),
                ("git commit -F - <<'EOF'\nDon't stop & nohup it\nEOF", False),
                ("curl http://x/#frag && echo ok", False), ("ls # nohup x &", False), ("tail -n 20 log", False)):
            self.assertIsNone(why(command, background), command)

    def test_monitor_and_other_tools_are_exempt(self):
        self.assertIsNone(why("while true; do date; sleep 5; done", tool="Monitor"))
        self.assertIsNone(why("nohup x &", tool="Write"))


class Deadline(unittest.TestCase):
    def test_the_timeout_head_gives_the_deadline_in_seconds(self):
        self.assertEqual(guard.deadline("timeout 2h zsh gate.sh > gate.out 2>&1"), 7200)
        self.assertEqual(guard.deadline("A=1 timeout -s KILL 45m make"), 2700)
        self.assertEqual(guard.deadline("timeout 90 make"), 90)
        self.assertIsNone(guard.deadline("make; timeout 1h x"))
        self.assertIsNone(guard.deadline("timeout 0 make"))
        self.assertIsNone(guard.deadline("echo 'unbalanced"))


if __name__ == "__main__":
    unittest.main()
