"""Strips secrets before anything is sent. A last line of defense, not a license to paste keys."""

import os
import re
import unicodedata

HIDDEN = "[redacted]"

# Keep the label, and match the full token alphabet including padding (RFC 6750 section 2.1).
BEARER = re.compile(r"(Bearer\s+)([A-Za-z0-9._~+/=\-]{16,})", re.I | re.ASCII)

LONG_HEX = re.compile(r"\b[0-9a-f]{40,}\b")  # long hex strings are usually keys
PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\b(?:gh[pousr]|github_pat)_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bglpat-[A-Za-z0-9_\-]{20,}"),  # GitLab
    re.compile(r"\bxox[abeoprs]-[A-Za-z0-9\-]{10,}"),  # Slack
    re.compile(r"\bAIza[A-Za-z0-9_\-]{35}"),  # Google
    re.compile(r"\b[sr]k_(?:live|test)_[A-Za-z0-9]{16,}"),  # Stripe
    re.compile(r"\bwhsec_[A-Za-z0-9+/=]{16,}"),
    re.compile(r"\bSG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,}"),  # SendGrid
    re.compile(r"\bnpm_[A-Za-z0-9]{36}"),
    re.compile(r"\bpypi-[A-Za-z0-9_\-]{50,}"),
    re.compile(r"\bhf_[A-Za-z0-9]{30,}"),  # Hugging Face
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),  # a signed login token
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),  # AWS
    re.compile(r"\bLTAI[0-9A-Za-z]{12,}\b"),  # Alibaba Cloud
    re.compile(r"\bAKID[0-9A-Za-z]{32}\b"),  # Tencent Cloud
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    LONG_HEX,
]
PASSWORD_IN_ADDRESS = re.compile(r"(://[^\s:/@]+:)[^\s/@]{3,}(?=@)")  # https://user:password@host

# Where secrets sit in the key files our agent may read. A password has no shape of its own, so go by what's around it.
IN_KEY_FILES = [
    re.compile(
        r"""(?:key|secret|token|passwd|password|pwd|credential)[\w-]*["']?\s*[:=]\s*["']?([^\s"',]{6,})""", re.I
    ),
    re.compile(r"://[^\s:/@]+:([^\s@]{6,})@"),  # https://user:password@host
    re.compile(r"\blogin\s+\S+\s+password\s+(\S{6,})"),  # .netrc
    re.compile(r"^([A-Za-z0-9+/=]{40,})$", re.M),  # one line of a private key
]
CHARS_PER_BATCH = 1_000_000

# Which rule fired, in words for whoever wrote the message, see findings()
KEY_SHAPE = "the shape of a key"
HEX_DIGITS = "a long string of hex digits"
IN_AN_ADDRESS = "a password inside an address"
FROM_A_KEY_FILE = "a value from one of your owner's key files"
ON_THE_LIST = "a phrase from your owner's list"
CARD_NUMBER = "the shape of a card number"
BLANKED = "something BREG blanks in what goes out"
ONLY_HERE = (ON_THE_LIST, CARD_NUMBER)  # what findings() looks for and redact() doesn't
# 13 to 19 digits as a payment card has them: in one piece, or in the groups they are printed in. _luhn() has the rest
CARD = re.compile(
    r"(?<![\w-])(?:[2-6]\d{12,18}|[2-6]\d{3}(?:[ -]\d{4}){3}(?:[ -]\d{3})?|3\d{3}[ -]\d{6}[ -]\d{4,5})(?![\w-])"
)


def _secrets_in(paths, patterns):
    """Collect the actual secrets from these files. Only used for matching, never sent."""
    for path in paths:
        path = os.path.expanduser(path)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8", errors="ignore") as file:
                previous = []
                while lines := file.readlines(CHARS_PER_BATCH):
                    # Use whole lines. Keep enough across batches for "login user password value" on four lines.
                    lines = previous + lines
                    content = "".join(lines)
                    for pattern in patterns:
                        for match in pattern.finditer(content):
                            yield match.groups()[-1]
                    previous = [line for line in lines if line.strip()][-3:]
        except OSError:
            continue


def known_secrets(config):
    """Values visible now. Keep them in memory for one run in case a file changes before the answer."""
    secrets = set(_secrets_in(config["secret_files"], [BEARER]))
    secrets.update(_secrets_in(config["unlocked"], IN_KEY_FILES))
    return secrets


def redact(text, config, before=()):
    secrets = known_secrets(config)
    secrets.update(before)
    for secret in sorted(secrets, key=len, reverse=True):  # longest first, in case one contains another
        text = text.replace(secret, HIDDEN)
    text = BEARER.sub(r"\g<1>" + HIDDEN, text)
    for pattern in PATTERNS:
        text = pattern.sub(HIDDEN, text)
    return PASSWORD_IN_ADDRESS.sub(r"\g<1>" + HIDDEN, text)


def _luhn(digits):
    """Whether these digits end in the check digit that every payment card number carries."""
    total = 0
    for place, digit in enumerate(reversed(digits)):
        number = int(digit) * (2 if place % 2 else 1)
        total += number - 9 if number > 9 else number
    return total % 10 == 0


def _in_one_spelling(text):
    """A text as it is compared with the owner's list: letters and digits without case, width or accents, and one
    space for whatever stands between them. Returns (that, [where in the text each of its characters came from])."""
    folded, origin = [], []
    for index, char in enumerate(text):
        for piece in unicodedata.normalize("NFKD", unicodedata.normalize("NFKD", char).casefold()):
            if unicodedata.category(piece)[0] == "M" or unicodedata.category(piece) == "Cf":
                continue  # an accent, or a character that doesn't show
            piece = piece if piece.isalnum() else " "
            if piece == " " and folded[-1:] in ([], [" "]):
                continue
            if folded[-1:] == [" "] and _no_gaps(piece) and _no_gaps(folded[-2]):
                del folded[-1], origin[-1]  # where words aren't set apart, a gap between two letters says nothing
            folded.append(piece)
            origin.append(index)
    return "".join(folded), origin


def _no_gaps(char):
    """Whether this letter is of a script that puts no gaps between words, as far as its category tells."""
    return unicodedata.category(char) == "Lo"


def _between_words(folded, at):
    """Whether a word can begin or end at this place. In a script that puts no gaps between words, anywhere."""
    if at in (0, len(folded)):
        return True
    return " " in folded[at - 1 : at + 1] or _no_gaps(folded[at - 1]) or _no_gaps(folded[at])


def _on_the_list(text, never):
    """Where a phrase of the owner's list is in this text: [(start, end)]. As it was listed, in any letter case and
    inside a longer word; and as whole words, whatever stands between them: two spaces, a dash, a line break."""
    listed = [never] if isinstance(never, str) else never if isinstance(never, (list, tuple)) else []
    wanted = (str, int, float)  # a number without quotes is still what the owner listed
    phrases = [str(phrase).strip() for phrase in listed if isinstance(phrase, wanted) and not isinstance(phrase, bool)]
    folded, origin = _in_one_spelling(text)
    spans = []
    for phrase in filter(None, phrases):
        spans += [match.span() for match in re.finditer(re.escape(phrase), text, re.I)]
        words = _in_one_spelling(phrase)[0].strip()
        at = folded.find(words) if words else -1
        while at >= 0:
            if _between_words(folded, at) and _between_words(folded, at + len(words)):
                spans.append((origin[at], origin[at + len(words) - 1] + 1))
            at = folded.find(words, at + 1)
    return spans


def findings(text, config, never=()):
    """Where redact() would change this text, where a phrase from `never` is, and where it holds a card number.
    Changes nothing. Returns [(line number, that line with the find masked, which rule fired)], empty when the text
    can go as it is.

    For a message whose writer is right there to fix it. Such a message is refused whole: one that went out with holes
    in it would mislead its reader. It must refuse whatever redact() takes out, or talk would be held to a lower
    standard than an answer.
    """
    spans = [(match.start(2), match.end(2), KEY_SHAPE) for match in BEARER.finditer(text)]
    for secret in known_secrets(config):
        spans += [(*match.span(), FROM_A_KEY_FILE) for match in re.finditer(re.escape(secret), text) if secret]
    for pattern in PATTERNS:
        rule = HEX_DIGITS if pattern is LONG_HEX else KEY_SHAPE
        spans += [(*match.span(), rule) for match in pattern.finditer(text)]
    spans += [(match.end(1), match.end(), IN_AN_ADDRESS) for match in PASSWORD_IN_ADDRESS.finditer(text)]
    spans += [(*span, ON_THE_LIST) for span in _on_the_list(text, never)]
    spans += [(*match.span(), CARD_NUMBER) for match in CARD.finditer(text) if _luhn(re.sub(r"\D", "", match.group()))]
    spans.sort()
    # A find can run over several lines. Keep the line breaks, so that every line keeps its number
    masked, at = [], 0
    for start, end, _ in spans:
        if end > at:
            start = max(start, at)
            masked += [text[at:start], HIDDEN, "\n" * text.count("\n", start, end)]
            at = end
    lines = "".join([*masked, text[at:]]).split("\n")
    found = []
    for start, _, rule in spans:
        number = text.count("\n", 0, start)
        if (number + 1, lines[number], rule) not in found:
            found.append((number + 1, lines[number], rule))
    redacted = redact(text, config)
    if redacted != text and all(rule in ONLY_HERE for _, _, rule in found):
        # The rules above have fallen behind redact(). Still refuse, and show the line as it would have gone out
        after = redacted.split("\n")
        number = next((i for i, (old, new) in enumerate(zip(text.split("\n"), after)) if old != new), 0)
        found.append((number + 1, after[number], BLANKED))
    return found
