"""Server-side sensitive data scrubbing utilities."""

import re
from typing import Any

REDACTED_PLACEHOLDER = "[REDACTED]"

# Exact normalized keys (lowercase, '-' replaced with '_') to always redact.
SENSITIVE_EXACT_KEYS = frozenset(
    {
        "authorization",
        "cookie",
        "cookies",
        "set_cookie",
        "x_api_key",
        "api_key",
        "apikey",
        "password",
        "passwd",
        "token",
        "access_token",
        "refresh_token",
        "otp",
        "secret",
        "credit_card",
    }
)

# Normalized substrings that reliably indicate credential/secret fields.
SENSITIVE_SUBSTRINGS = (
    "password",
    "passwd",
    "secret",
    "apikey",
    "api_key",
    "credit_card",
    "authorization",
    "set_cookie",
)

# Inline patterns for scrubbing secrets embedded inside freeform log/header strings.
_BEARER_RE = re.compile(
    r"(?i)\b(Bearer)\s+(?!\[REDACTED\])([^\s\"';,}]+)"
)
_AUTH_BASIC_RE = re.compile(
    r"(?i)(authorization\s*[:=]\s*['\"]?basic\s+)(?!\[REDACTED\])([^\s\"';,}]+)"
)
_STANDALONE_BASIC_RE = re.compile(
    r"\b(Basic)\s+(?!\[REDACTED\])"
    r"(?=[A-Za-z0-9+/=]*[0-9+/=]|[A-Za-z0-9+/=]*[A-Z][A-Za-z0-9+/=]*[a-z]|[A-Za-z0-9+/=]*[a-z][A-Za-z0-9+/=]*[A-Z])"
    r"([A-Za-z0-9+/]{4,}={0,2})(?=[\s\"';,}]|$)"
)
_URL_CREDENTIALS_RE = re.compile(
    r"(https?://)([^/\s:@]+):([^/\s@]+)@",
    flags=re.IGNORECASE,
)
_INLINE_HEADER_RE = re.compile(
    r"(?im)(^|[\r\n]\s*)(authorization|set-cookie|cookie|x-api-key)\s*:\s*"
    r"(?!\[REDACTED\]|Bearer\s+\[REDACTED\]|Basic\s+\[REDACTED\])([^\r\n]+)"
)
_INLINE_KV_RE = re.compile(
    r"(?i)\b(authorization|set-cookie|cookie|x-api-key|api_key|apikey|password|passwd|"
    r"access_token|refresh_token|token|otp|secret|credit_card)\s*=\s*"
    r"(?!\[REDACTED\])([^\s&;\"',}]+)"
)
_INLINE_JSON_KV_RE = re.compile(
    r"(?i)([\"'])(authorization|cookie|set-cookie|x-api-key|api_key|apikey|password|passwd|"
    r"token|access_token|refresh_token|otp|secret|credit_card)\1\s*:\s*([\"'])"
    r"(?!\[REDACTED\])([^\"']*)\3"
)


def _normalize_key(key: str) -> str:
    """Convert camelCase/kebab-case key names into lowercase underscore form."""
    snake = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key.strip())
    return snake.replace("-", "_").lower()


def is_sensitive_key(key: Any) -> bool:
    """Return True if a dictionary or header key represents sensitive data."""
    if not isinstance(key, str):
        return False
    normalized = _normalize_key(key)
    if normalized in SENSITIVE_EXACT_KEYS:
        return True
    if any(sub in normalized for sub in SENSITIVE_SUBSTRINGS):
        return True
    parts = [part for part in normalized.split("_") if part]
    if "otp" in parts:
        return True
    if normalized.endswith("_token") or normalized.endswith("_api_key"):
        return True
    return False


def scrub_string(value: str) -> str:
    """Scrub Bearer tokens, Basic auth strings, and inline secrets from a string."""
    if not value:
        return value
    scrubbed = _URL_CREDENTIALS_RE.sub(
        rf"\1{REDACTED_PLACEHOLDER}:{REDACTED_PLACEHOLDER}@", value
    )
    scrubbed = _BEARER_RE.sub(rf"\1 {REDACTED_PLACEHOLDER}", scrubbed)
    scrubbed = _AUTH_BASIC_RE.sub(rf"\1{REDACTED_PLACEHOLDER}", scrubbed)
    scrubbed = _STANDALONE_BASIC_RE.sub(rf"\1 {REDACTED_PLACEHOLDER}", scrubbed)
    scrubbed = _INLINE_JSON_KV_RE.sub(
        rf"\1\2\1: \3{REDACTED_PLACEHOLDER}\3", scrubbed
    )
    scrubbed = _INLINE_KV_RE.sub(rf"\1={REDACTED_PLACEHOLDER}", scrubbed)
    scrubbed = _INLINE_HEADER_RE.sub(
        lambda m: (
            m.group(0)
            if m.group(3).strip().lower().startswith(("bearer ", "basic "))
            and REDACTED_PLACEHOLDER in m.group(3)
            else f"{m.group(1)}{m.group(2)}: {REDACTED_PLACEHOLDER}"
        ),
        scrubbed,
    )
    return scrubbed


def scrub_sensitive_data(data: Any) -> Any:
    """Recursively scrub sensitive keys and secret patterns in logs and metadata."""
    if isinstance(data, dict):
        # Support HAR-style header arrays: [{"name": "Authorization", "value": "..."}]
        header_name = data.get("name") or data.get("key")
        has_sensitive_pair = (
            isinstance(header_name, str)
            and is_sensitive_key(header_name)
            and "value" in data
        )
        cleaned = {}
        for k, v in data.items():
            if is_sensitive_key(k):
                cleaned[k] = REDACTED_PLACEHOLDER
            elif has_sensitive_pair and k == "value":
                cleaned[k] = REDACTED_PLACEHOLDER
            else:
                cleaned[k] = scrub_sensitive_data(v)
        return cleaned

    if isinstance(data, (list, tuple)):
        return [scrub_sensitive_data(item) for item in data]

    if isinstance(data, str):
        return scrub_string(data)

    return data
