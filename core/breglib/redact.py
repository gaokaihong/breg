"""发出之前删掉密钥。这是最后一道，不能代替“别把密钥贴进问题里”。"""

import os
import re

HIDDEN = "[已隐去]"

PATTERNS = [
    re.compile(r"(?<=Bearer )[A-Za-z0-9._\-]{16,}"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\b(?:ghp|gho|github_pat)_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),  # AWS
    re.compile(r"\bLTAI[0-9A-Za-z]{12,}\b"),  # 阿里云
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"\b[0-9a-f]{40,}\b"),  # 很长的十六进制串，多半是钥匙
]


def _known_secrets(paths):
    """从本机指定的文件里取出已知钥匙，只用来比对，不外传。"""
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
