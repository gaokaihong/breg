"""Strips secrets before anything is sent. A last line of defense, not a license to paste keys."""

import os
import re

HIDDEN = "[已隐去]"

PATTERNS = [
    re.compile(r"(?<=Bearer )[A-Za-z0-9._\-]{16,}"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\b(?:ghp|gho|github_pat)_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),  # AWS
    re.compile(r"\bLTAI[0-9A-Za-z]{12,}\b"),  # Alibaba Cloud
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"\b[0-9a-f]{40,}\b"),  # long hex strings are usually keys
]


# Where secrets sit in the key files our agent may read. A password has no shape of its own, so go by what's around it.
IN_KEY_FILES = [
    re.compile(
        r"""(?:key|secret|token|passwd|password|pwd|credential)[\w-]*["']?\s*[:=]\s*["']?([^\s"',]{6,})""", re.I
    ),
    re.compile(r"://[^\s:/@]+:([^\s@]{6,})@"),  # https://user:password@host
    re.compile(r"\blogin\s+\S+\s+password\s+(\S{6,})"),  # .netrc
    re.compile(r"^([A-Za-z0-9+/=]{40,})$", re.M),  # one line of a private key
]
MAX_KEY_FILE_CHARS = 1_000_000


def _secrets_in(paths, patterns):
    """Collect the actual secrets from these files. Only used for matching, never sent."""
    for path in paths:
        try:
            with open(os.path.expanduser(path), encoding="utf-8", errors="ignore") as file:
                content = file.read(MAX_KEY_FILE_CHARS)
        except OSError:
            continue
        for pattern in patterns:
            yield from pattern.findall(content)


def redact(text, config):
    secrets = set(_secrets_in(config["secret_files"], [re.compile(r"Bearer\s+([0-9A-Za-z._\-]{16,})")]))
    secrets.update(_secrets_in(config["unlocked"], IN_KEY_FILES))
    for secret in sorted(secrets, key=len, reverse=True):  # longest first, in case one contains another
        text = text.replace(secret, HIDDEN)
    for pattern in PATTERNS:
        text = pattern.sub(HIDDEN, text)
    return text
