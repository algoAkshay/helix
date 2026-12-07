"""Regression tests for secret and PII redaction (Bearer tokens, IPv6, Card boundaries)."""

from __future__ import annotations

import time

import pytest

from helix_core.redaction import (
    _BEARER,
    _CARD,
    _IPV6_CANDIDATE,
    PII_PLACEHOLDER,
    REDACTION_PLACEHOLDER,
    _replace_bearer,
    _replace_ipv6,
    contains_secret,
    redact,
    scan_secrets,
)


def _join(*parts: str) -> str:
    """Assemble fake secret literals from fragments to avoid tripping secret scanners."""
    return "".join(parts)


# --- Bearer tokens -----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Authorization: Bearer myshorttoken123456",
            f"Authorization: Bearer {REDACTION_PLACEHOLDER}",
        ),
        (
            "Bearer tok_1234",
            f"Bearer {REDACTION_PLACEHOLDER}",
        ),
        (
            "Bearer abcd1234",
            f"Bearer {REDACTION_PLACEHOLDER}",
        ),
        (
            "Authorization: Bearer " + "A1b2C3d4E5f6G7h8" * 3,
            f"Authorization: Bearer {REDACTION_PLACEHOLDER}",
        ),
        (
            "Authorization: Bearer "
            + _join("eyJhbGciOiJIUzI1NiJ9", ".", "eyJzdWIiOiIxMjM0In0", ".", "abcDEFghiJKLmno"),
            f"Authorization: Bearer {REDACTION_PLACEHOLDER}",
        ),
        (
            "authorization: bearer myshorttoken123456",
            f"authorization: bearer {REDACTION_PLACEHOLDER}",
        ),
        (
            "use bearer tok-99_ab.cd~+/= end",
            f"use bearer {REDACTION_PLACEHOLDER} end",
        ),
        (
            "Use Authorization: Bearer myshorttoken123456.",
            f"Use Authorization: Bearer {REDACTION_PLACEHOLDER}.",
        ),
    ],
)
def test_bearer_tokens_redacted_always(text: str, expected: str) -> None:
    assert contains_secret(text) is True
    for pii in (False, True):
        out = redact(text, pii=pii)
        assert out == expected
        assert contains_secret(out) is False
        assert redact(out, pii=pii) == out


@pytest.mark.parametrize(
    "text",
    [
        "the bearer of bad news",
        "the bearer certificates arrived yesterday",
        "Bearer Responsibility in contracts",
        "basic setup without credentials",
        "Bearer ",
        "Bearer",
        "Bearer abcd123",
    ],
)
def test_bearer_prose_and_non_bearer_untouched(text: str) -> None:
    assert contains_secret(text) is False
    assert redact(text, pii=False) == text
    assert redact(text, pii=True) == text


# --- IPv4 --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "prod server ip is 192.168.10.42 on port 5432",
            f"prod server ip is {PII_PLACEHOLDER} on port 5432",
        ),
        ("bind 0.0.0.0 and 255.255.255.255.", f"bind {PII_PLACEHOLDER} and {PII_PLACEHOLDER}."),
    ],
)
def test_ipv4_redacted_only_when_pii_true(text: str, expected: str) -> None:
    assert redact(text, pii=False) == text
    assert redact(text, pii=True) == expected


@pytest.mark.parametrize("text", ["bad ip 999.1.1.1", "partial ip 1.2.3 here"])
def test_ipv4_invalid_untouched(text: str) -> None:
    assert redact(text, pii=False) == text
    assert redact(text, pii=True) == text


# --- IPv6 --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "gateway ipv6 is 2001:0db8:85a3:0000:0000:8a2e:0370:7334",
            f"gateway ipv6 is {PII_PLACEHOLDER}",
        ),
        ("loopback ::1 ok", f"loopback {PII_PLACEHOLDER} ok"),
        ("link-local fe80::1.", f"link-local {PII_PLACEHOLDER}."),
        ("zone fe80::1%eth0, up", f"zone {PII_PLACEHOLDER}, up"),
        ("host 2001:db8::8a2e:370:7334 ready", f"host {PII_PLACEHOLDER} ready"),
        ("mapped ::ffff:192.0.2.1 done", f"mapped {PII_PLACEHOLDER} done"),
        ("url https://[::1]:8080/api", f"url https://[{PII_PLACEHOLDER}]:8080/api"),
    ],
)
def test_ipv6_redacted_only_when_pii_true(text: str, expected: str) -> None:
    assert redact(text, pii=False) == text
    out = redact(text, pii=True)
    assert out == expected
    assert redact(out, pii=True) == out


@pytest.mark.parametrize(
    "text",
    [
        "timestamp 12:30:45 today",
        "meeting at 10:15",
        "mac aa:bb:cc:dd:ee:ff",
        "version v1.2.3",
        "empty :: alone",
        "bad double a::b::c",
        "too many 1:2:3:4:5:6:7:8:9",
        "non-hex 2001:db8::zzzz",
        "cpp std::vector<int>",
    ],
)
def test_ipv6_invalid_and_lookalikes_untouched(text: str) -> None:
    assert redact(text, pii=False) == text
    assert redact(text, pii=True) == text


# --- Card numbers ------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "card 4111111111111111 and non-luhn 4111111111111112",
            f"card {PII_PLACEHOLDER} and non-luhn 4111111111111112",
        ),
        ("spaced 4111 1111 1111 1111 ok", f"spaced {PII_PLACEHOLDER} ok"),
        ("dashed 4111-1111-1111-1111 ok", f"dashed {PII_PLACEHOLDER} ok"),
        ("len13 4111111111119.", f"len13 {PII_PLACEHOLDER}."),
        ("len19 4111111111111111110, next", f"len19 {PII_PLACEHOLDER}, next"),
        ("wrapped (4111-1111-1111-1111)", f"wrapped ({PII_PLACEHOLDER})"),
    ],
)
def test_card_preserves_spacing_and_punctuation(text: str, expected: str) -> None:
    assert redact(text, pii=False) == text
    out = redact(text, pii=True)
    assert out == expected
    assert redact(out, pii=True) == out


@pytest.mark.parametrize(
    "text",
    [
        "order 1234567812345671 shipped",
        "non-luhn 4111111111111112 ok",
        "timestamp 9999999999999991 ok",
        "too short 123456789012 ok",
        "too long 41111111111111111111 ok",
    ],
)
def test_non_luhn_digit_runs_untouched(text: str) -> None:
    assert redact(text, pii=False) == text
    assert redact(text, pii=True) == text


# --- All existing secret & PII types + spacing -------------------------------


@pytest.mark.parametrize(
    ("label", "secret"),
    [
        ("openai_sk", _join("sk-", "ABCDEFGHIJKLMNOPQRSTUVWX")),
        ("openai_proj", _join("sk-proj-", "abcdefghijklmnopqrstuvwxyz1234567890")),
        ("google_aiza", _join("AIza", "SyDaBcDeFgHiJkLmNoPqRsTuVwXyZ012345")),
        ("github_ghp", _join("ghp_", "012345678901234567890123456789012345")),
        ("github_pat", _join("github_pat_", "A" * 62)),
        ("slack_xox", _join("xoxb", "-123456789012-", "abcdefghijklmnop")),
        ("slack_xapp", _join("xapp-1-", "A0123456789-abcdef")),
        ("stripe", _join("sk", "_live_", "0123456789abcdefABCDEF01")),
        ("aws_akia", _join("AKIA", "IOSFODNN7EXAMPLE")),
        ("aws_asia", _join("ASIA", "IOSFODNN7EXAMPLE")),
        ("jwt", _join("eyJhbGciOiJIUzI1NiJ9", ".", "eyJzdWIiOiIxMjM0In0", ".", "abcDEFghiJKLmno")),
        ("pem", "-----BEGIN RSA PRIVATE KEY-----\nabc123\n-----END RSA PRIVATE KEY-----"),
        ("gitlab", _join("glpat-", "abcdefghij0123456789")),
        ("npm", _join("npm_", "0123456789abcdefghijklmnopqrstuvwxyz")),
        ("do", _join("dop_v1_", "a" * 64)),
        ("sendgrid", _join("SG.", "A" * 22, ".", "B" * 22)),
        ("conn_uri", _join("postgres://admin:", "hunter2", "@db.internal:5432/app")),
        ("kv_api_key", "api_key=my_short_secret"),
        ("kv_password", "password: supersecret"),
        ("high_entropy", "aZ9kQ2mx7Lp3Wq8Rt5Yv2Bn6Mk1Jh4Gf0Dc"),
    ],
)
def test_existing_secrets_detected_and_spacing_preserved(label: str, secret: str) -> None:
    text = f"prefix {secret} suffix"
    assert contains_secret(text) is True, label
    assert scan_secrets(text), label
    out = redact(text, pii=False)
    assert out == f"prefix {REDACTION_PLACEHOLDER} suffix", label
    assert contains_secret(out) is False, label
    assert redact(out, pii=False) == out


@pytest.mark.parametrize(
    ("text", "expected_pii"),
    [
        ("email dev@example.com.", f"email {PII_PLACEHOLDER}."),
        ("phone (555) 123-4567!", f"phone {PII_PLACEHOLDER}!"),
        ("ip 192.168.10.42,", f"ip {PII_PLACEHOLDER},"),
        ("ipv6 2001:db8::1;", f"ipv6 {PII_PLACEHOLDER};"),
        ("ssn 123-45-6789)", f"ssn {PII_PLACEHOLDER})"),
        ("card 4111111111111111.", f"card {PII_PLACEHOLDER}."),
    ],
)
def test_pii_toggle_and_punctuation_preserved(text: str, expected_pii: str) -> None:
    assert redact(text, pii=False) == text
    out = redact(text, pii=True)
    assert out == expected_pii
    assert redact(out, pii=True) == out


# --- Adversarial performance (no catastrophic backtracking) -------------------


@pytest.mark.parametrize(
    "payload",
    [
        "1:2:3:4:" * 1250 + "g",
        "1 2 3 4 " * 1250,
        "4-1-1-1-" * 1250,
        "Bearer " + ("a" * 10000),
        'password: "' + ("a" * 10000),
        'api_key="' + ('a\\"' * 4000) + 'x"',
        "Authorization:" + ("%20" * 3000) + "Bearer",
        "Authorization: Digest " + ("k=v, " * 2000),
    ],
)
def test_adversarial_long_inputs_are_fast(payload: str) -> None:
    t0 = time.perf_counter()
    redact(payload, pii=True)
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.5, f"redaction took {elapsed:.3f}s on {len(payload)}-char input"


def test_updated_patterns_linear_on_20k_inputs() -> None:
    for payload, fn in [
        ("1:2:3:4:" * 2500 + "g", lambda s: _IPV6_CANDIDATE.sub(_replace_ipv6, s)),
        ("4-1-1-1-" * 2500, lambda s: _CARD.sub(lambda m: m.group(0), s)),
        ("Bearer " + ("a" * 20000), lambda s: _BEARER.sub(_replace_bearer, s)),
    ]:
        t0 = time.perf_counter()
        fn(payload)
        elapsed = time.perf_counter() - t0
        assert elapsed < 0.05, f"pattern took {elapsed:.3f}s on {len(payload)}-char input"


# --- Part A (Run 2): Auth schemes, quotes, punctuation, X-API-Key, %20 --------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A1: Basic auth
        (
            "Authorization: Basic dXNlcjpwYXNz",
            f"Authorization: Basic {REDACTION_PLACEHOLDER}",
        ),
        (
            "authorization: basic YWRtaW4=",
            f"authorization: basic {REDACTION_PLACEHOLDER}",
        ),
        (
            "Use Authorization: Basic abc123def456.",
            f"Use Authorization: Basic {REDACTION_PLACEHOLDER}.",
        ),
        # A2: Token, ApiKey, Digest schemes
        (
            "Authorization: Token myshorttoken123456",
            f"Authorization: Token {REDACTION_PLACEHOLDER}",
        ),
        (
            "Authorization: ApiKey abcdef123456",
            f"Authorization: ApiKey {REDACTION_PLACEHOLDER}",
        ),
        (
            "Authorization: Api-Key key_998877",
            f"Authorization: Api-Key {REDACTION_PLACEHOLDER}",
        ),
        (
            "Authorization: Digest deadbeef1234",
            f"Authorization: Digest {REDACTION_PLACEHOLDER}",
        ),
        (
            'Authorization: Digest username="Mufasa", realm="test", nonce="dcd98", response="6629fae"',
            f"Authorization: Digest {REDACTION_PLACEHOLDER}",
        ),
        (
            'Send Authorization: Digest username="Mufasa", response="6629fae" and retry.',
            f"Send Authorization: Digest {REDACTION_PLACEHOLDER} and retry.",
        ),
        # A3: Quoted assignment values (keep key + quotes, unquoted unchanged)
        (
            'password: "my secret pass"',
            f'password: "{REDACTION_PLACEHOLDER}"',
        ),
        (
            "secret: 'my secret pass'",
            f"secret: '{REDACTION_PLACEHOLDER}'",
        ),
        (
            'api_key="my secret key"',
            f'api_key="{REDACTION_PLACEHOLDER}"',
        ),
        (
            'password: "my secret pass", user="alice"',
            f'password: "{REDACTION_PLACEHOLDER}", user="alice"',
        ),
        (
            r'token: "my \"escaped\" secret" ok',
            f'token: "{REDACTION_PLACEHOLDER}" ok',
        ),
        # A4: Trailing punctuation preserved for unquoted assignments & URIs
        (
            "api_key=my_short_secret, next=1",
            f"{REDACTION_PLACEHOLDER}, next=1",
        ),
        (
            "token=abc12345; path=/",
            f"{REDACTION_PLACEHOLDER}; path=/",
        ),
        (
            "(api_key=my_short_secret)",
            f"({REDACTION_PLACEHOLDER})",
        ),
        (
            "[secret=hunter2]",
            f"[{REDACTION_PLACEHOLDER}]",
        ),
        (
            "{passwd=hunter2}",
            f"{{{REDACTION_PLACEHOLDER}}}",
        ),
        (
            "Use password: secret123.",
            f"Use {REDACTION_PLACEHOLDER}.",
        ),
        (
            '("api_key=my_short_secret")',
            f'("{REDACTION_PLACEHOLDER}")',
        ),
        (
            "db postgres://admin:hunter2@db.internal:5432/app, ok",
            f"db {REDACTION_PLACEHOLDER}, ok",
        ),
        # A5: X-API-Key header preserves header name
        (
            "X-API-Key: myshortkey123",
            f"X-API-Key: {REDACTION_PLACEHOLDER}",
        ),
        (
            "x-api-key: myshortkey123",
            f"x-api-key: {REDACTION_PLACEHOLDER}",
        ),
        (
            'X-API-Key: "my secret key", host=prod',
            f'X-API-Key: "{REDACTION_PLACEHOLDER}", host=prod',
        ),
        (
            "x-api-key=tok_12345; next=2",
            f"x-api-key={REDACTION_PLACEHOLDER}; next=2",
        ),
        # A6: URL-encoded %20 between Authorization: / scheme / token
        (
            "Authorization:%20Bearer%20myshorttoken123456",
            f"Authorization:%20Bearer%20{REDACTION_PLACEHOLDER}",
        ),
        (
            "Authorization:%20Bearer%20token",
            f"Authorization:%20Bearer%20{REDACTION_PLACEHOLDER}",
        ),
        (
            "Authorization:%20Basic%20dXNlcjpwYXNz",
            f"Authorization:%20Basic%20{REDACTION_PLACEHOLDER}",
        ),
        (
            "Authorization:%20Token%20myshorttoken123456",
            f"Authorization:%20Token%20{REDACTION_PLACEHOLDER}",
        ),
        (
            "https://example.com/cb?h=Authorization:%20Bearer%20myshorttoken123456&x=1",
            f"https://example.com/cb?h=Authorization:%20Bearer%20{REDACTION_PLACEHOLDER}&x=1",
        ),
    ],
)
def test_part_a_redaction_fixes_exact_and_idempotent(text: str, expected: str) -> None:
    assert contains_secret(text) is True
    assert scan_secrets(text)
    for pii in (False, True):
        out = redact(text, pii=pii)
        assert out == expected
        assert contains_secret(out) is False
        assert scan_secrets(out) == []
        assert redact(out, pii=pii) == out


@pytest.mark.parametrize(
    "text",
    [
        "basic setup guide for beginners",
        "token budget limit reached today",
        "digest authentication is covered in rfc 7616",
        "api key rotation happens every quarter",
        "the x-api-key header is required",
        'password: ""',
        "secret: ''",
        "https://example.com/search?q=basic%20setup%20token%20budget&msg=hello%20world",
    ],
)
def test_part_a_prose_and_empty_quotes_untouched(text: str) -> None:
    assert contains_secret(text) is False
    assert redact(text, pii=False) == text
    assert redact(text, pii=True) == text


@pytest.mark.parametrize(
    ("text", "expected_pii_false", "expected_pii_true"),
    [
        (
            "key is " + _join("sk-proj-", "abcdefghijklmnopqrstuvwxyz1234567890"),
            f"key is {REDACTION_PLACEHOLDER}",
            f"key is {REDACTION_PLACEHOLDER}",
        ),
        (
            "token is " + _join("ghp_", "abcdefghijklmnopqrstuvwxyz0123456789"),
            f"token is {REDACTION_PLACEHOLDER}",
            f"token is {REDACTION_PLACEHOLDER}",
        ),
        (
            "aws id " + _join("AKIA", "IOSFODNN7EXAMPLE"),
            f"aws id {REDACTION_PLACEHOLDER}",
            f"aws id {REDACTION_PLACEHOLDER}",
        ),
        (
            "contact me at akshay.singh@example.com for access",
            "contact me at akshay.singh@example.com for access",
            f"contact me at {PII_PLACEHOLDER} for access",
        ),
        (
            "prod server ip is 192.168.10.42 on port 5432",
            "prod server ip is 192.168.10.42 on port 5432",
            f"prod server ip is {PII_PLACEHOLDER} on port 5432",
        ),
        (
            "ssn 123-45-6789 stored here",
            "ssn 123-45-6789 stored here",
            f"ssn {PII_PLACEHOLDER} stored here",
        ),
        (
            "Authorization: Bearer myshorttoken123456",
            f"Authorization: Bearer {REDACTION_PLACEHOLDER}",
            f"Authorization: Bearer {REDACTION_PLACEHOLDER}",
        ),
        (
            "hf_token is " + _join("hf_", "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"),
            f"hf_token is {REDACTION_PLACEHOLDER}",
            f"hf_token is {REDACTION_PLACEHOLDER}",
        ),
        (
            "gateway ipv6 is 2001:0db8:85a3:0000:0000:8a2e:0370:7334",
            "gateway ipv6 is 2001:0db8:85a3:0000:0000:8a2e:0370:7334",
            f"gateway ipv6 is {PII_PLACEHOLDER}",
        ),
        (
            "card 4111111111111111 and non-luhn 4111111111111112",
            "card 4111111111111111 and non-luhn 4111111111111112",
            f"card {PII_PLACEHOLDER} and non-luhn 4111111111111112",
        ),
    ],
)
def test_audit_10_samples_regression_replay(
    text: str, expected_pii_false: str, expected_pii_true: str
) -> None:
    out_false = redact(text, pii=False)
    out_true = redact(text, pii=True)
    assert out_false == expected_pii_false
    assert out_true == expected_pii_true
    assert contains_secret(out_false) is False
    assert contains_secret(out_true) is False
    assert redact(out_false, pii=False) == out_false
    assert redact(out_true, pii=True) == out_true


# --- Part 7b (Run 3): JSON-quoted keys & X-Auth-Token ----------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('"api_key": "secret123"', f'"api_key": "{REDACTION_PLACEHOLDER}"'),
        ('{"password":"hunter2"}', f'{{"password":"{REDACTION_PLACEHOLDER}"}}'),
        (
            '{"api_key": "k1", "secret": "s2", "token": "t3", "client_secret": "c4"}',
            f'{{"api_key": "{REDACTION_PLACEHOLDER}", "secret": "{REDACTION_PLACEHOLDER}", '
            f'"token": "{REDACTION_PLACEHOLDER}", "client_secret": "{REDACTION_PLACEHOLDER}"}}',
        ),
        ("{'passwd': 'p9'}", f"{{'passwd': '{REDACTION_PLACEHOLDER}'}}"),
        ("X-Auth-Token: mytoken1234", f"X-Auth-Token: {REDACTION_PLACEHOLDER}"),
        ("x-auth-token=short_tok; path=/", f"x-auth-token={REDACTION_PLACEHOLDER}; path=/"),
        ('"X-API-Key": "k_json_123"', f'"X-API-Key": "{REDACTION_PLACEHOLDER}"'),
        ('"X-Auth-Token": "t_json_123"', f'"X-Auth-Token": "{REDACTION_PLACEHOLDER}"'),
    ],
)
def test_json_quoted_keys_and_x_auth_token_redacted(raw: str, expected: str) -> None:
    assert contains_secret(raw) is True
    out = redact(raw)
    assert out == expected
    assert contains_secret(out) is False
    assert redact(out) == out  # idempotent


def test_json_quoted_key_false_positives_and_adversarial_timing() -> None:
    benign = [
        '{"api_key": ""}',
        '{"status": "ok", "password_policy": "strong"}',
        "the X-Auth-Token header is optional",
        'she wrote "password" in the docs without a value',
    ]
    for s in benign:
        assert contains_secret(s) is False
        assert redact(s) == s

    for payload in [
        '"api_key": "' + ("a" * 10000),
        '"api_key": "' + ('a\\"' * 4000) + 'x"',
        "X-Auth-Token: " + ("b" * 10000),
    ]:
        t0 = time.perf_counter()
        redact(payload, pii=True)
        elapsed = time.perf_counter() - t0
        assert elapsed < 0.5, f"redaction took {elapsed:.3f}s"
