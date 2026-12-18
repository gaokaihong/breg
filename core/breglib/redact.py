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


def _known_secrets(paths):
    """Collect known keys from user-listed files. Only used for matching, never sent."""
    for path in paths:
        try:
            with open(os.path.expanduser(path), encoding="utf-8", errors="ignore") as file:
                yield from re.findall(r"Bearer\s+([0-9A-Za-z._\-]{16,})", file.read())
        except OSError:
            continue


def redact(text, config):
    for secret in _known_secrets(config["secret_files"]):
        text = text.replace(secret, HIDDEN)
    for pattern in PATTERNS:
        text = pattern.sub(HIDDEN, text)
    return text
