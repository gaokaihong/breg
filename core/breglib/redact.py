"""Strips secrets before anything is sent. A last line of defense, not a license to paste keys."""

import os
import re

HIDDEN = "[redacted]"

PATTERNS = [
    re.compile(r"(?<=Bearer )[A-Za-z0-9._\-]{16,}"),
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
    re.compile(r"\b[0-9a-f]{40,}\b"),  # long hex strings are usually keys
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


def known_secrets(config):
    """Values visible now. Keep them in memory for one run in case a file changes before the answer."""
    secrets = set(_secrets_in(config["secret_files"], [re.compile(r"Bearer\s+([0-9A-Za-z._\-]{16,})")]))
    secrets.update(_secrets_in(config["unlocked"], IN_KEY_FILES))
    return secrets


def redact(text, config, before=()):
    secrets = known_secrets(config)
    secrets.update(before)
    for secret in sorted(secrets, key=len, reverse=True):  # longest first, in case one contains another
        text = text.replace(secret, HIDDEN)
    for pattern in PATTERNS:
        text = pattern.sub(HIDDEN, text)
    return PASSWORD_IN_ADDRESS.sub(r"\g<1>" + HIDDEN, text)
