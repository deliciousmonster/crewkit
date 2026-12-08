"""guard.background: a Bash call whose work can outlive it is refused, with the bounded shape named."""
import unittest

from crewkit.crew import agents
from crewkit.hooks import guard, shell

# The line a load subagent ran on 2026-11-30: a detached sampler and a nohup docker run, neither bounded.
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

    def test_a_command_that_does_not_parse_is_refused_and_told_to_fix_the_quoting(self):
        for command, err in (("echo 'unbalanced", "unclosed '"), ("echo $(date", "unclosed $("),
                             ('echo "a```"', "unclosed `")):
            reason = why(command)
            self.assertIn(f"does not parse as shell words ({err})", reason)
            self.assertNotIn(guard.BOUNDED, reason)

    def test_a_script_fed_to_a_shell_is_read(self):
        for command in ("bash <<EOF\nsleep 99 &\nEOF", "cat <<'EOF' | sh\nsleep 9 &\nEOF", "echo 'sleep 99 &' | sh",
                        "sh <<< 'x &'", "printf 'make\\nsrv &\\n' | bash -s", "zsh -l <<-EOF\n\tsrv &\n\tEOF\nls"):
            self.assert_refused(command, says="no later `wait`")
        self.assert_refused("bash <<EOF\nnohup y\nEOF", says="`nohup`")

    def test_a_wrapper_and_its_options_are_peeled(self):
        for command in ("env -i sh -c 'sleep 99 &'", "env -u A sh -c 'x &'", "nice -n 5 sh -c 'x &'",
                        "caffeinate -i sh -c 'x &'", "sudo sh -c 'x &'", "sudo -u root bash -c 'x &'",
                        "bash -c -l 'x &'", "xargs sh -c '{} &'", "xargs -I {} sh -c '{} &'", "time -p sh -c 'x &'",
                        "command -p sh -c 'x &'", "exec -a n sh -c 'x &'", "stdbuf -oL sh -c 'x &'",
                        "eval 'sleep 99 &'", "x=$(srv &)", "echo \"$(srv &)\"", "echo `srv &`",
                        "x=$(bash <<EOF\nsrv &\nEOF\n)"):
            self.assert_refused(command, says="no later `wait`")
        self.assert_refused("env -i nohup x", says="`nohup`")
        self.assert_refused("coproc srv", says="`coproc`")
        self.assert_refused("at now <<< make", says="`at`")


    def test_a_detached_container_or_session_is_refused_and_run_in_the_foreground(self):
        for command in ("docker run -d img", "docker run --detach img", "podman run -d img", "docker run -itd img",
                        "docker run -e A=1 -v x:y --name n -d img", "docker -H h container run -d img",
                        "docker run --detach=true img", "docker exec -d c sh", "docker compose up -d",
                        "docker compose -f a.yml up web --detach", "docker-compose up -d", "docker compose up --wait",
                        "sh -c 'docker run -d img'"):
            self.assert_refused(command, says="Run the container in the foreground")
            self.assertIn("in the foreground with `--rm`", why(command))
        for command in ("screen -dm sleep 9999", "screen -d -m x", "screen -dmS name x", "tmux new -d",
                        "tmux new-session -d", "tmux -L s new -s x -d", "tmux new-window", "tmux splitw -h"):
            self.assert_refused(command, says="outlives the call")

    def test_every_command_in_a_background_list_is_bounded(self):
        for command in ("timeout 45m sleep 9; sleep 99999", "timeout 1h make && make", "timeout 1h a | tail -5",
                        "timeout 1h a\nb", "timeout 1h a $(sleep 99)", "timeout 1h a `sleep 99`",
                        "timeout 1h diff <(sleep 99) f", "(timeout 1h a); b"):
            self.assert_refused(command, True, "so must every command in its list")

    def test_a_background_deadline_past_the_ceiling_is_refused(self):
        self.assert_refused("timeout 9999d sleep 9", True, "past the 24h ceiling")
        self.assert_refused("timeout 25h make", True, "a `timeout` of 25h is past the 24h ceiling")
        self.assert_refused("timeout 1h a; timeout 2d b", True, "past the 24h ceiling")
        self.assertIsNone(why("timeout 24h make", True))
        self.assertIn(f"`timeout <duration>`, at most {guard.CEILING // 3600}h", agents.BACKGROUND)


class Allowed(unittest.TestCase):
    def test_bounded_and_foreground_shapes_pass(self):
        for command, background in (
                ("a && b", False), ("cmd > f 2>&1", False), ("cmd &> f", False), ("echo 'x & y'", False),
                ("timeout 2h cargo test", True), (SAMPLER, True), ("X=1 timeout -k 10s 45m make", True),
                ("gtimeout --signal=KILL 90 make", True),
                ("srv & W=$!; curl localhost; kill $W; wait $W", False),
                ("while read l; do echo $l; done < f", False),
                ("git commit -F - <<'EOF'\nDon't stop & nohup it\nEOF", False),
                ("curl http://x/#frag && echo ok", False), ("ls # nohup x &", False), ("tail -n 20 log", False),
                ("timeout 1h make; timeout 1m echo done", True), ("timeout 1h a & timeout 1h b & wait", True),
                ("timeout 1h a | timeout 1h tail -5", True), ("timeout 1h make \"$(timeout 5s git rev-parse HEAD)\"", True),
                ("timeout 2h sh -c 'make; sleep 99999 | tail'", True),
                ("docker run --rm img ls -d /", False), ("timeout 1h docker run --rm --name n img", True),
                ("docker run --detach=false img", False), ("docker compose up", False), ("docker ps -a", False),
                ("screen -ls", False), ("tmux new -s d", False), ("tmux ls", False)):
            self.assertIsNone(why(command, background), command)

    def test_a_comment_or_a_quoted_ampersand_is_not_an_operator(self):
        for command in ("ls\n# it's a comment\nls", "make  # don't stop & nohup\nls", 'echo "&" | cat',
                        "echo $((1&2))", "grep '&' f", "echo a\\&b", "echo ${x:-&}", 'echo "a & b $(date)"',
                        "echo 'x &' | grep x", "bash <<EOF\nmake\nEOF", "sh script.sh < in", "yes | head -n 3",
                        "git commit -m \"$(cat <<'EOF'\nDon't stop & go (now\nEOF\n)\"", "echo $(tr a b <<<x)",
                        "echo $(( 1 << 2 ))"):
            self.assertIsNone(why(command), command)
        self.assertIn("`nohup`", why("ls # it's\nnohup x"))
        self.assertIn("`yes`", why("yes | cat > f"))

    def test_monitor_and_other_tools_are_exempt(self):
        self.assertIsNone(why("while true; do date; sleep 5; done", tool="Monitor"))
        self.assertIsNone(why("nohup x &", tool="Write"))


class Deadline(unittest.TestCase):
    def test_the_timeout_head_gives_the_deadline_in_seconds(self):
        self.assertEqual(shell.deadline("timeout 2h zsh gate.sh > gate.out 2>&1"), 7200)
        self.assertEqual(shell.deadline("A=1 timeout -s KILL 45m make"), 2700)
        self.assertEqual(shell.deadline("timeout 90 make"), 90)
        self.assertIsNone(shell.deadline("make; timeout 1h x"))
        self.assertIsNone(shell.deadline("timeout 0 make"))
        self.assertIsNone(shell.deadline("echo 'unbalanced"))


if __name__ == "__main__":
    unittest.main()
