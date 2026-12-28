"""Everything here is written in English. app/translations and the pages ending in .zh-CN.md hold the rest.

These keep the languages from drifting apart, and links from going nowhere. Nothing is run or built.
"""

import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, "core")
CHINESE = os.path.join("app", "translations", "zh-Hans.lproj", "Localizable.strings")
# CJK characters and their punctuation, full-width forms included
FOREIGN = re.compile("[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]")
SAID_IN = ("agent.py", "config.py", "daemon.py", "lock.py", "mailbox.py", "process.py", "responder.py", "updates.py")


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as file:
        return file.read()


def translations():
    """{English: Chinese}, with the escapes undone."""
    pairs = re.findall(r'^"((?:[^"\\]|\\.)*)" = "((?:[^"\\]|\\.)*)";$', read(CHINESE), re.M)
    return {_plain(english): _plain(chinese) for english, chinese in pairs}


def _plain(text):
    return re.sub(r'\\(["\\])', r"\1", text.replace("\\n", "\n"))


def without_values(text):
    """The same sentence, whether a value is written \\(name), %@, %2$@ or {me}."""
    return re.sub(r"%(?:\d+\$)?(?:@|lld)|\{me\}", "%", text.replace("%%", "\0")).replace("\0", "%%")


def in_the_app():
    """Every t("...") in the interface."""
    found = set()
    for name in os.listdir(os.path.join(ROOT, "app")):
        if name.endswith(".swift"):
            source = read(os.path.join("app", name))
            for match in re.finditer(r'\bt\("', source):
                found.add(_literal(source, match.end()))
    return found


def _literal(source, at):
    """A Swift string from just after its opening quote, with every \\(value) turned into a %."""
    text = ""
    while source[at] != '"':
        if source.startswith("\\(", at):
            depth, at = 1, at + 2
            while depth:
                depth += (source[at] == "(") - (source[at] == ")")
                at += 1
            text += "\0"
        else:
            step = 2 if source[at] == "\\" else 1
            text += source[at : at + step]
            at += step
    has_values = "\0" in text
    text = _plain(text)
    return (text.replace("%", "%%") if has_values else text).replace("\0", "%")


def from_the_daemon():
    """Sentences the daemon hands to the app, or BREG writes to the other side in place of an agent."""
    code = (
        "import breg\nfrom breglib import daemon, mailbox, updates, responder as r\n"
        "me = {'me_name': '{me}'}\n"
        "said = [meaning for _, meaning in mailbox.NO_CONNECTION] + [mailbox.NOT_PLAIN, updates.NOT_A_CONTINUATION, mailbox.NOTHING_TO_ADD, daemon.STILL_RUNNING, breg.KEPT]\n"
        "said += [r.LIMIT_REACHED, r.NOTHING_OPEN, r.SEEN_TOO_LATE]\n"
        "said += [r._failure_note(why, kind, me) for why in r.FAILED for kind in ('answer', 'reflect')]\n"
        "print('\\0'.join(said))"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=CORE, check=True)
    said = set(result.stdout.rstrip("\n").split("\0"))
    for name in SAID_IN:
        said.update(
            re.findall(
                r'raise (?:process\.)?(?:RuntimeError|Failed)\((?:"\w+", )?"([^"%]+)"\)', read("core/breglib/" + name)
            )
        )
    said.update(re.findall(r'return "([A-Z][^"%]+)"', read("core/breglib/updates.py")))
    said.update(re.findall(r'raise RuntimeError\("([^"%]+)"\)', read("core/breglib/access.py")))
    return {without_values(text) for text in said}


def tracked_files():
    listed = subprocess.run(["git", "-C", ROOT, "ls-files", "-z", "-co", "--exclude-standard"], capture_output=True)
    return [path for path in listed.stdout.decode().split("\0") if os.path.isfile(os.path.join(ROOT, path))]


def without_code(page):
    return re.sub(r"^```.*?^```$", "", page, flags=re.M | re.S)


def links(page):
    return re.findall(r"\]\(([^)\s]+)\)", without_code(page))


def anchors(page):
    """What GitHub calls the headings of a page."""
    return {re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-") for title in _headings(page)}


def _headings(page):
    return re.findall(r"^#+ (.+)$", without_code(page), re.M)


class LanguageTest(unittest.TestCase):
    def test_every_sentence_is_translated_and_no_translation_is_left_over(self):
        translated = {without_values(english) for english in translations()}
        said = in_the_app() | from_the_daemon()
        self.assertEqual(sorted(said - translated), [], "said, but not in " + CHINESE)
        self.assertEqual(sorted(translated - said), [], "in %s, but not said anywhere" % CHINESE)

    def test_translations_use_the_same_values(self):
        for english, chinese in translations().items():
            values = [sorted(re.findall(r"%(?:\d+\$)?(@|lld)", text)) for text in (english, chinese)]
            self.assertEqual(set(values[0]), set(values[1]), english)

    def test_everything_else_is_in_english(self):
        found = []
        for path in tracked_files():
            if path.startswith("app/translations/") or path.endswith(".zh-CN.md"):
                continue
            try:
                lines = read(path).splitlines()
            except UnicodeDecodeError:
                continue  # pictures and the built app
            found += ["%s:%d" % (path, i) for i, line in enumerate(lines, 1) if FOREIGN.search(line)]
        self.assertEqual(found, [], "translations go in app/translations, translated pages end in .zh-CN.md")

    def test_a_translated_page_says_the_same(self):
        """Not word for word, which no test can tell. But a section, a table row, a command or a link that is only in
        one of the two means that somebody changed one and forgot the other."""

        def outline(page):
            text = without_code(page)
            return {
                "headings": [len(marks) for marks in re.findall(r"^(#+) ", text, re.M)],
                "tables": [line.count("|") for line in text.splitlines() if line.startswith("|")],
                "bullets": len(re.findall(r"^(?:- |\d+\. )", text, re.M)),
                "commands": re.findall(r"^```sh$.*?^```$", page, re.M | re.S),
                "blocks": len(re.findall(r"^```\w*$", page, re.M)),
                "links": sorted(link.split("#")[0].replace(".zh-CN.md", ".md") for link in links(page)),
            }

        pages = [path for path in tracked_files() if path.endswith(".zh-CN.md")]
        self.assertTrue(pages)
        for path in pages:
            self.assertEqual(outline(read(path.replace(".zh-CN.md", ".md"))), outline(read(path)), path)

    def test_links_lead_somewhere(self):
        for path in tracked_files():
            if not path.endswith(".md"):
                continue
            for link in links(read(path)):
                if "://" in link:
                    continue
                target, _, anchor = link.partition("#")
                target = os.path.normpath(os.path.join(os.path.dirname(path), target)) if target else path
                self.assertTrue(os.path.exists(os.path.join(ROOT, target)), "%s links to %s" % (path, link))
                if anchor:
                    self.assertIn(anchor, anchors(read(target)), "%s links to %s" % (path, link))


if __name__ == "__main__":
    unittest.main()
