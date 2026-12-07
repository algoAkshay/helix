"""Secret + PII redaction — runs BEFORE any storage or model call (an invariant).

Removes API keys, tokens, private keys, connection strings, and (optionally) PII so secrets
never enter a strand or reach an LLM provider. See docs/SECURITY_MODEL.md §5 and ADR-025.

Two layers:
  * **Secrets** are ALWAYS redacted (high-confidence patterns + a conservative entropy gate).
    This is the hard, non-negotiable gate — `contains_secret` must be False after `redact`.
  * **PII** (emails, phones, card numbers, IPs, SSNs) is redacted when `pii=True`
    (the engine default, gated by `Config.redact_pii`). Card numbers are Luhn-checked to
    cut false positives.

Stdlib-only, deterministic, $0. `scan_secrets` adds an advisory entropy sweep for the
review queue / gate logging without changing the round-trip guarantee.
"""

from __future__ import annotations

import ipaddress
import math
import re

REDACTION_PLACEHOLDER = "«redacted»"
PII_PLACEHOLDER = "«pii»"

# --- secret patterns (high-confidence; order matters, most specific first) ---
_SECRET_PATTERNS: list[re.Pattern[str]] = [
    re.compile(
        r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----[\s\S]+?-----END[^\n]+-----"
    ),
    re.compile(r"sk-(?:proj-)?[A-Za-z0-9_-]{20,}"),  # OpenAI (incl. project keys)
    re.compile(r"AIza[0-9A-Za-z\-_]{35}"),  # Google API keys
    re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}"),  # GitHub PAT / OAuth / refresh / server tokens
    re.compile(r"github_pat_[A-Za-z0-9_]{60,}"),  # GitHub fine-grained PAT
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),  # Slack tokens
    re.compile(r"\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}\b"),  # Stripe
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),  # AWS access key id
    re.compile(r"\bASIA[0-9A-Z]{16}\b"),  # AWS temporary access key id
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),  # JWT
    re.compile(r"\bxapp-[0-9]-[A-Za-z0-9-]{10,}\b"),  # Slack app-level token
    re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b"),  # GitLab PAT
    re.compile(r"\bnpm_[A-Za-z0-9]{36}\b"),  # npm token
    re.compile(r"\bdop_v1_[a-f0-9]{64}\b"),  # DigitalOcean token
    re.compile(r"\bSG\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\b"),  # SendGrid
]
# Back-compat alias (older imports referenced _PATTERNS).
_PATTERNS = _SECRET_PATTERNS

_TRAILING_SECRET_PUNCT = ",;)]}.\"'"

# Match `Authorization: Bearer <token>` or bare `Bearer <token>` (case-insensitive),
# accepting either whitespace or URL-encoded `%20` between header/scheme/token.
# Bare `Bearer <word>` in prose (e.g. "bearer certificates") is ignored when `<word>` is a plain
# alphabetic word (^[A-Za-z][a-z]*$) with <8 chars or no digits/token symbols/mixed case;
# explicit `Authorization:` headers redact any >=4-char token to catch short header secrets.
_BEARER = re.compile(
    r"(?i)(\b(?:authorization(?:[ \t]|%20)*:(?:[ \t]|%20)+)?bearer(?:[ \t]|%20)+)"
    r"([A-Za-z0-9._~+/=-]+)"
)
_PLAIN_ALPHA_WORD = re.compile(r"^[A-Za-z][a-z]*$")

# Explicit `Authorization:` schemes Basic, Token, ApiKey/Api-Key (preserves header + scheme).
_AUTH_HEADER = re.compile(
    r"(?i)(\bauthorization(?:[ \t]|%20)*:(?:[ \t]|%20)+"
    r"(?:basic|token|api-?key)(?:[ \t]|%20)+)"
    r"([A-Za-z0-9._~+/=-]{4,})"
)

# `Authorization: Digest <params or token>` confined to a single line.
_DIGEST_PAIR = (
    r"""[A-Za-z0-9_.-]+(?:[ \t]|%20)*=(?:[ \t]|%20)*"""
    r"""(?:"[^"\r\n]*"|'[^'\r\n]*'|[^\s,;)\]}\r\n"']+)"""
)
_AUTH_DIGEST = re.compile(
    rf"(?i)(\bauthorization(?:[ \t]|%20)*:(?:[ \t]|%20)+digest(?:[ \t]|%20)+)"
    rf"(?P<val>{_DIGEST_PAIR}(?:(?:[ \t]|%20)*,(?:[ \t]|%20)*{_DIGEST_PAIR})*"
    rf"|[A-Za-z0-9._~+/=-]{{4,}})"
)


def _kv_prefix(keys_pat: str) -> str:
    return rf"""(?:"{keys_pat}"|'{keys_pat}'|\b{keys_pat}\b)[ \t]*[:=][ \t]*"""


_KV_VAL = r"""(?:"(?P<dq>(?:\\.|[^"\\\r\n])*)"|'(?P<sq>(?:\\.|[^'\\\r\n])*)'|(?P<uq>\S+))"""
_X_API_KEY = re.compile(rf"(?i)(?P<prefix>{_kv_prefix(r'x-(?:api-key|auth-token)')}){_KV_VAL}")
_CONNECTION_URI = re.compile(r"[a-z][a-z0-9+.\-]*://[^/\s:@]+:[^/\s:@]+@[^\s]+")
_ASSIGNMENT = re.compile(
    rf"(?i)(?P<prefix>{_kv_prefix(r'(?:api[_-]?key|secret|token|password|passwd|client[_-]?secret)')}){_KV_VAL}"
)

# --- PII patterns (only redacted when pii=True) ---
_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)[\s.-]?)?\d{3}[\s.-]?\d{4}(?!\d)")
_IPV4 = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
# Flat character-class scan (zero nested quantifiers); candidates with >=2 colons are validated
# strictly via stdlib ipaddress.IPv6Address.
_IPV6_CANDIDATE = re.compile(r"[A-Za-z0-9_.:]+(?:%[A-Za-z0-9._-]+)?")
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
# Separators ([ -]) only appear between digits so trailing spaces/dashes are never swallowed.
_CARD = re.compile(r"\b\d(?:[ -]?\d){12,18}\b")  # candidate card; Luhn-checked before redacting

# Tokens this long with high entropy and a mixed charset look like secrets even without a
# known prefix. Conservative thresholds keep English prose and IDs/hashes from tripping.
_ENTROPY_MIN_LEN = 24
_ENTROPY_MIN_BITS = 4.0
_TOKEN_RE = re.compile(r"[A-Za-z0-9+/_=-]{%d,}" % _ENTROPY_MIN_LEN)


def _shannon(s: str) -> float:
    """Shannon entropy (bits per char) of a string."""
    if not s:
        return 0.0
    counts: dict[str, int] = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    n = len(s)
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


def _mixed_charset(s: str) -> bool:
    return bool(re.search(r"[a-z]", s)) and bool(re.search(r"[A-Z0-9]", s))


def _looks_secret(tok: str) -> bool:
    return (
        len(tok) >= _ENTROPY_MIN_LEN and _mixed_charset(tok) and _shannon(tok) >= _ENTROPY_MIN_BITS
    )


def _luhn_ok(digits: str) -> bool:
    ds = [int(c) for c in digits if c.isdigit()]
    if not 13 <= len(ds) <= 19:
        return False
    total, parity = 0, len(ds) % 2
    for i, d in enumerate(ds):
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _split_bearer_match(prefix: str, raw_tok: str) -> tuple[str, str] | None:
    tok = raw_tok.rstrip(".")
    trailing = raw_tok[len(tok) :]
    if "authorization" in prefix.lower():
        return (tok, trailing) if len(tok) >= 4 else None
    if len(tok) < 8 or _PLAIN_ALPHA_WORD.fullmatch(tok):
        return None
    return tok, trailing


def _replace_bearer(m: re.Match[str]) -> str:
    prefix, raw_tok = m.group(1), m.group(2)
    parsed = _split_bearer_match(prefix, raw_tok)
    if parsed is None:
        return m.group(0)
    _, trailing = parsed
    return f"{prefix}{REDACTION_PLACEHOLDER}{trailing}"


def _has_bearer_secret(text: str) -> bool:
    return any(
        _split_bearer_match(m.group(1), m.group(2)) is not None for m in _BEARER.finditer(text)
    )


def _split_auth_token(raw_tok: str) -> tuple[str, str] | None:
    tok = raw_tok.rstrip(".")
    trailing = raw_tok[len(tok) :]
    return (tok, trailing) if len(tok) >= 4 else None


def _replace_auth_header(m: re.Match[str]) -> str:
    prefix, raw_tok = m.group(1), m.group(2)
    parsed = _split_auth_token(raw_tok)
    if parsed is None:
        return m.group(0)
    _, trailing = parsed
    return f"{prefix}{REDACTION_PLACEHOLDER}{trailing}"


def _replace_digest(m: re.Match[str]) -> str:
    prefix, raw_val = m.group(1), m.group("val")
    if "=" in raw_val:
        return f"{prefix}{REDACTION_PLACEHOLDER}"
    parsed = _split_auth_token(raw_val)
    if parsed is None:
        return m.group(0)
    _, trailing = parsed
    return f"{prefix}{REDACTION_PLACEHOLDER}{trailing}"


def _has_auth_header_secret(text: str) -> bool:
    if any(_split_auth_token(m.group(2)) is not None for m in _AUTH_HEADER.finditer(text)):
        return True
    for m in _AUTH_DIGEST.finditer(text):
        raw_val = m.group("val")
        if "=" in raw_val or _split_auth_token(raw_val) is not None:
            return True
    return False


def _replace_kv(m: re.Match[str], *, keep_prefix_unquoted: bool) -> str:
    prefix = m.group("prefix")
    for grp, quote in (("dq", '"'), ("sq", "'")):
        quoted = m.group(grp)
        if quoted is not None:
            if not quoted or quoted == REDACTION_PLACEHOLDER:
                return m.group(0)
            return f"{prefix}{quote}{REDACTION_PLACEHOLDER}{quote}"
    raw_uq = m.group("uq")
    assert raw_uq is not None
    val = raw_uq.rstrip(_TRAILING_SECRET_PUNCT)
    trailing = raw_uq[len(val) :]
    if not val or val == REDACTION_PLACEHOLDER:
        return m.group(0)
    if keep_prefix_unquoted:
        return f"{prefix}{REDACTION_PLACEHOLDER}{trailing}"
    return f"{REDACTION_PLACEHOLDER}{trailing}"


def _has_kv_secret(pattern: re.Pattern[str], text: str) -> bool:
    for m in pattern.finditer(text):
        for grp in ("dq", "sq"):
            quoted = m.group(grp)
            if quoted is not None:
                if quoted and quoted != REDACTION_PLACEHOLDER:
                    return True
                break
        else:
            raw_uq = m.group("uq")
            assert raw_uq is not None
            val = raw_uq.rstrip(_TRAILING_SECRET_PUNCT)
            if val and val != REDACTION_PLACEHOLDER:
                return True
    return False


def _replace_uri(m: re.Match[str]) -> str:
    raw = m.group(0)
    val = raw.rstrip(_TRAILING_SECRET_PUNCT)
    trailing = raw[len(val) :]
    return f"{REDACTION_PLACEHOLDER}{trailing}" if val else raw


def _replace_ipv6(m: re.Match[str]) -> str:
    raw = m.group(0)
    if raw.count(":") < 2:
        return raw
    clean = raw.rstrip(".")
    trailing = raw[len(clean) :]
    host = clean.split("%", 1)[0]
    if not host or host == "::":
        return raw
    try:
        ipaddress.IPv6Address(clean)
    except ValueError:
        return raw
    return f"{PII_PLACEHOLDER}{trailing}"


def redact(text: str, *, pii: bool = False, entropy: bool = True) -> str:
    """Return text with detected secrets (and, if `pii`, PII) replaced by placeholders.

    `entropy=True` also masks high-entropy secret-looking tokens that match no known prefix.
    """
    text = _BEARER.sub(_replace_bearer, text)
    text = _AUTH_HEADER.sub(_replace_auth_header, text)
    text = _AUTH_DIGEST.sub(_replace_digest, text)
    text = _X_API_KEY.sub(lambda m: _replace_kv(m, keep_prefix_unquoted=True), text)
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(REDACTION_PLACEHOLDER, text)
    text = _CONNECTION_URI.sub(_replace_uri, text)
    text = _ASSIGNMENT.sub(lambda m: _replace_kv(m, keep_prefix_unquoted=False), text)
    if entropy:
        text = _TOKEN_RE.sub(
            lambda m: REDACTION_PLACEHOLDER if _looks_secret(m.group(0)) else m.group(0), text
        )
    if pii:
        text = redact_pii(text)
    return text


def redact_pii(text: str) -> str:
    """Redact common PII. Card numbers are Luhn-validated to avoid masking ordinary digit runs."""
    text = _EMAIL.sub(PII_PLACEHOLDER, text)
    text = _SSN.sub(PII_PLACEHOLDER, text)
    text = _CARD.sub(lambda m: PII_PLACEHOLDER if _luhn_ok(m.group(0)) else m.group(0), text)
    text = _IPV6_CANDIDATE.sub(_replace_ipv6, text)
    text = _IPV4.sub(PII_PLACEHOLDER, text)
    text = _PHONE.sub(PII_PLACEHOLDER, text)
    return text


def contains_secret(text: str) -> bool:
    """True if a known-pattern OR high-entropy secret remains. Round-trips with `redact`."""
    if (
        _has_bearer_secret(text)
        or _has_auth_header_secret(text)
        or _has_kv_secret(_X_API_KEY, text)
        or any(p.search(text) for p in _SECRET_PATTERNS)
        or _CONNECTION_URI.search(text) is not None
        or _has_kv_secret(_ASSIGNMENT, text)
    ):
        return True
    return any(_looks_secret(t) for t in _TOKEN_RE.findall(text))


def scan_secrets(text: str) -> list[dict[str, str]]:
    """Advisory sweep: list detected secrets with a masked preview (for gate logs / review).

    Never returns the raw secret — only its kind and a short masked hint.
    """
    findings: list[dict[str, str]] = []
    if _has_bearer_secret(text):
        findings.append({"kind": "bearer-token", "hint": "«detected»"})
    if _has_auth_header_secret(text):
        findings.append({"kind": "auth-header", "hint": "«detected»"})
    if _has_kv_secret(_X_API_KEY, text):
        findings.append({"kind": "x-api-key", "hint": "«detected»"})
    names = [
        "private-key",
        "openai-key",
        "google-key",
        "github-token",
        "github-pat-fine",
        "slack-token",
        "stripe-key",
        "aws-key",
        "aws-temp-key",
        "jwt",
        "slack-app-token",
        "gitlab-pat",
        "npm-token",
        "do-token",
        "sendgrid-key",
    ]
    for name, pattern in zip(names, _SECRET_PATTERNS):
        if pattern.search(text):
            findings.append({"kind": name, "hint": "«detected»"})
    if _CONNECTION_URI.search(text):
        findings.append({"kind": "connection-uri", "hint": "«detected»"})
    if _has_kv_secret(_ASSIGNMENT, text):
        findings.append({"kind": "assignment", "hint": "«detected»"})
    for tok in _TOKEN_RE.findall(text):
        if _looks_secret(tok):
            findings.append({"kind": "high-entropy", "hint": tok[:4] + "…" + tok[-2:]})
    return findings
