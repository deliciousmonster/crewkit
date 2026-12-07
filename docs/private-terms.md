# Private terms

A public repository should hold no private name, path or address. `crewkit denylist` scans the
files `git ls-files` lists, except `uv.lock`, against a list kept outside the repository:
`$CREWKIT_PRIVATE_TERMS`, or `~/.config/crewkit/private-terms`, with one case-insensitive regex per
line and `#` comments. A hit prints as `path:line: term N`, where N is the term's line in the list;
the term itself is never printed, so a failing log doesn't leak it. With no list installed the term
scan is skipped and the reason printed.

A structural check runs with or without a list: a `/Users/<name>/` or `/home/<name>/` path, or an
email address outside `example.com`, `example.org`, `example.net` and `users.noreply.github.com`,
is a hit, as is any other address apart from a `noreply` or `no-reply` one. A repository allows the
public addresses and paths its own mechanism names in `.crewkit-allow` at its root, one regex per line
searched in each address or path found; it never allows a private term, and an entry that allows
nothing prints as a note. Exit codes are 0 clean, 1 hits, 2 an unreadable list or a bad regex.

A crew's test is three lines:

```python
class PrivateTerms(unittest.TestCase):
    def test_clean(self):
        denylist.assert_clean(self, ROOT)
```

It fails on a hit and skips, with the reason, when the structural check passes and no list is
installed. To stop a hit before it is committed, run it as a pre-commit hook:

```yaml
# .pre-commit-config.yaml
repos:
  - repo: local
    hooks:
      - id: private-terms
        name: private terms
        entry: uv run crewkit denylist
        language: system
        pass_filenames: false
```

crewkit's CI runs the term scan only when the repository secret `PRIVATE_TERMS` is set: the step
writes it to a temporary file and points `CREWKIT_PRIVATE_TERMS` at it. Without the secret, and on
forks, the step skips.
