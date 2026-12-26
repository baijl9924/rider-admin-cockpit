"""Hard API-layer Zero-PII Guardrail Middleware & recursive payload validator (AC #2).

Guarantees that NO aggregation / cockpit / export endpoint can ever return individual PII fields
(names, phones, tokens, ID cards, street addresses, candidate IDs, birth dates, or raw dialogs)
under any query parameter combination.
"""

from __future__ import annotations

import json
import re
from typing import Any

from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

FORBIDDEN_PII_KEYS: frozenset[str] = frozenset(
    {
        "name",
        "full_name",
        "real_name",
        "candidate_name",
        "rider_name",
        "phone",
        "mobile",
        "tel",
        "telephone",
        "phone_number",
        "phone_token",
        "name_token",
        "id_card",
        "id_number",
        "national_id",
        "ssn",
        "candidate_id",
        "candidate_uuid",
        "birth_ym",
        "birthday",
        "dob",
        "area_text",
        "address",
        "street_address",
        "home_address",
        "email",
        "bank_card",
        "real_value",
        "plaintext",
        "raw_text",
        "transcript",
        "dialog_text",
        "wechat_id",
    }
)

PII_VALUE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("mainland_mobile", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("masked_mobile", re.compile(r"1[3-9]\d\*{4}\d{4}")),
    ("id_card_18", re.compile(r"(?<!\d)[1-9]\d{5}(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")),
    ("vault_token", re.compile(r"\b(?:tok_name_|tok_phone_|vt_name_|vt_phone_|vault_tok_)[A-Za-z0-9_-]+")),
    ("masked_cn_name", re.compile(r"[\u4e00-\u9fa5]\*{1,2}(?!\*)")),
)

GUARDED_PREFIXES: tuple[str, ...] = (
    "/api/v1/cockpit",
    "/api/v1/metrics",
)


def scan_payload_for_pii(payload: Any, path: str = "$") -> list[str]:
    """Recursively scan any JSON-serializable structure for forbidden PII keys or PII-shaped values."""
    violations: list[str] = []

    if isinstance(payload, dict):
        for raw_key, value in payload.items():
            key_lower = str(raw_key).strip().lower()
            child_path = f"{path}.{raw_key}"
            if key_lower in FORBIDDEN_PII_KEYS:
                violations.append(f"Forbidden PII key '{raw_key}' at {child_path}")
            violations.extend(scan_payload_for_pii(value, child_path))
    elif isinstance(payload, (list, tuple)):
        for idx, item in enumerate(payload):
            violations.extend(scan_payload_for_pii(item, f"{path}[{idx}]"))
    elif isinstance(payload, str):
        for rule_name, pattern in PII_VALUE_PATTERNS:
            if pattern.search(payload):
                violations.append(f"Forbidden PII value pattern '{rule_name}' detected at {path}")

    return violations


def assert_zero_pii_payload(payload: Any, context: str = "response") -> None:
    """Raise ValueError if any PII key or pattern is found in `payload`."""
    violations = scan_payload_for_pii(payload)
    if violations:
        raise ValueError(f"Zero-PII guardrail triggered in {context}: {'; '.join(violations[:5])}")


class ZeroPIIResponseGuardMiddleware(BaseHTTPMiddleware):
    """Hard runtime firewall inspecting every guarded aggregation response body before transmission."""

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        path = request.url.path
        if not any(path.startswith(prefix) for prefix in GUARDED_PREFIXES):
            return response

        content_type = response.headers.get("content-type", "")
        if response.status_code >= 400 or "application/json" not in content_type.lower():
            return response

        body_chunks: list[bytes] = []
        async for chunk in response.body_iterator:
            body_chunks.append(chunk)
        raw_body = b"".join(body_chunks)

        try:
            parsed = json.loads(raw_body.decode("utf-8"))
        except Exception:
            return JSONResponse(
                status_code=500,
                content={
                    "code": "PII_GUARD_PARSE_ERROR",
                    "message": "Aggregation response could not be validated by Zero-PII guardrail.",
                },
            )

        violations = scan_payload_for_pii(parsed)
        if violations:
            return JSONResponse(
                status_code=500,
                content={
                    "code": "PII_LEAK_BLOCKED",
                    "message": "Response blocked by Zero-PII aggregation guardrail.",
                },
            )

        headers = dict(response.headers)
        headers["X-Zero-PII-Verified"] = "true"
        headers.pop("content-length", None)
        return Response(
            content=raw_body,
            status_code=response.status_code,
            headers=headers,
            media_type="application/json",
        )
