"""Talk, tried offline: the two sides and the mailbox of test_breg.py, with talk switched on on both.

python3 -m unittest discover tests

No test in here starts a model. Where a fake agent runs, it is to see that talk leaves it alone.
"""

import json
import os
import subprocess
import sys
import unittest

import test_breg as base

# Put together here, so that scanners don't mistake this file for a leak
KEY = "ghp_" + "a1" * 15
COMMIT = "0123456789abcdef" * 2 + "01234567"


class TalkTest(unittest.TestCase):
    def setUp(self):
        base.BregTest.setUp(self)  # the same two sides, without running that class's tests a second time
        for side in (self.ann, self.bob):
            side.set(talk=True)

    tearDown = base.BregTest.tearDown
    DELIVER, PENDING = base.BregTest.DELIVER, base.BregTest.PENDING

    # ---------- The check before sending ----------

    FINDINGS = "import json\nfrom breglib.config import load_config\nfrom breglib.redact import findings\n"
    FINDINGS += "print(json.dumps(findings(%r, load_config(), %r)))"

    def findings(self, side, text, never=()):
        return [tuple(found) for found in json.loads(side.python(self.FINDINGS % (text, list(never))))]

    def test_the_check_finds_what_redaction_would_blank(self):
        """Where, and which rule, and never the value: whoever wrote the message is there to fix it."""
        env = os.path.join(self.ann.work, ".env")
        with open(env, "w") as file:
            file.write("DB_PASSWORD='correct-horse'\n")
        self.ann.set(unlocked=[env])
        text = "Nothing here.\nThe token is %s, try it.\n\nAnd redis://app:tr0ub4dor@cache, with correct-horse." % KEY
        found = self.findings(self.ann, text)
        self.assertEqual(
            found,
            [
                (2, "The token is [redacted], try it.", "the shape of a key"),
                (4, "And redis://app:[redacted]@cache, with [redacted].", "a password inside an address"),
                (4, "And redis://app:[redacted]@cache, with [redacted].", "a value from one of your owner's key files"),
            ],
        )
        self.assertEqual(self.findings(self.ann, "Nothing here.\npassword = value, as in the example"), [])
        (hexes,) = self.findings(self.ann, "at " + COMMIT)
        self.assertEqual(hexes, (1, "at [redacted]", "a long string of hex digits"))
        key = "-----BEGIN PRIVATE KEY-----\nMIIabc\nMIIdef\n-----END PRIVATE KEY-----"
        self.assertEqual(self.findings(self.ann, "see\n%s\nabove" % key), [(2, "[redacted]", "the shape of a key")])

    def test_the_check_agrees_with_redaction(self):
        """It refuses exactly what an answer would have blanked, so talk is never held to a lower standard."""
        token = os.path.join(self.ann.home, "settings")
        with open(token, "w") as file:
            file.write("Authorization: Bearer " + "value" * 4)
        self.ann.set(secret_files=[token])
        self.ann.python("""
from breglib.config import load_config
from breglib.redact import findings, redact
config = load_config()
samples = ["plain words", "Bearer " + "a1" * 9, "value" * 4, "sk-" + "a1" * 9, "https://me:hunter22@host/x",
           "0123456789abcdef" * 3, "password = value", "commit 75e7b5b1c2d3", "AKIA" + "A1" * 8]
for sample in samples:
    changed, found = redact(sample, config) != sample, findings(sample, config)
    assert changed == bool(found), (sample, found)
    assert all(redact(line, config) == line for _, line, _ in found), found
# Should the two ever drift apart, what redact() takes out is still refused
import breglib.redact as module
module.redact = lambda text, config: text.replace("drift", module.HIDDEN)
assert findings("no\\nsome drift here", config) == [(2, "some [redacted] here", module.BLANKED)]
""")

    def test_a_phrase_on_the_owners_list_is_found_in_any_letter_case(self):
        found = self.findings(self.ann, "For the Northwind account\nnorthWIND again", never=["northwind", "  "])
        rule = "a phrase from your owner's list"
        self.assertEqual(found, [(1, "For the [redacted] account", rule), (2, "[redacted] again", rule)])
        self.assertEqual(self.findings(self.ann, "For the Northwind account"), [], "the list is for talk only")

    def test_answers_are_redacted_as_before(self):
        self.bob.set(talk_never=["decided", "settled"])
        self.ann.run("ask", "How long is the lease?")
        self.bob.respond()
        answer = self.ann.read("a/bob")
        self.assertIn("[decided] We settled this. The key is [redacted]", answer)


if __name__ == "__main__":
    unittest.main()
