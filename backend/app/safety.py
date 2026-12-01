"""发布前明显 PII 扫描。宁可拦截并要求脱敏，不自动改写。"""

from __future__ import annotations

import re

PII_PATTERNS = {
    "手机号": re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    "身份证号": re.compile(r"(?<![0-9Xx])\d{6}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?![0-9Xx])"),
    "邮箱": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
}


class PIIDetected(ValueError):
    pass


def ensure_no_pii(*texts: str) -> None:
    combined = "\n".join(texts)
    detected = [name for name, pattern in PII_PATTERNS.items() if pattern.search(combined)]
    if detected:
        raise PIIDetected(f"知识内容包含疑似{'、'.join(detected)}，请先脱敏再保存或发布")
