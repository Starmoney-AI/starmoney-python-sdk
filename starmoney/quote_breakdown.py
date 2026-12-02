"""The quote's breakdown and total are required (0.3.85).

Owner, 2 Dec 2026: «No fall backs, if the bank sends us a quote, it must have a
breakdown AND a total. All the time.» :func:`require_quote_breakdown` is the one check
``payments.quote`` runs on every quote it returns (and on the ``deferred_quote`` of a
``RECIPIENT_HAS_NO_ACCOUNT`` refusal), so a consumer renders ``debits[]`` and
``debits_total_minor`` with no fallback and never adds anything up.

Needs a bank on 0.3.85 or later: an older bank's quote passes too (it already sends all
three), but only 0.3.85 makes them required on the bank side. Pin this SDK on an
environment only after that environment's bank serves 0.3.85.
"""
from __future__ import annotations

from typing import Any

from .exceptions import QuoteBreakdownMissingError

FEE_SOURCES = ("starmoney", "paying_account")


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def breakdown_problems(quote: Any) -> list[str]:
    """Every way ``quote`` falls short of a complete breakdown; ``[]`` when it is complete."""
    if not isinstance(quote, dict):
        return ["the quote is not an object"]
    problems: list[str] = []
    debits = quote.get("debits")
    if not isinstance(debits, list) or not debits:
        problems.append("debits is missing or empty")
        debits = []
    total = 0
    for i, debit in enumerate(debits):
        if not isinstance(debit, dict):
            problems.append(f"debits[{i}] is not an object")
            continue
        if not debit.get("account"):
            problems.append(f"debits[{i}].account is missing")
        lines = debit.get("lines")
        if not isinstance(lines, list) or not lines:
            problems.append(f"debits[{i}].lines is missing or empty")
            lines = []
        lines_sum, lines_ok = 0, True
        for j, line in enumerate(lines):
            if not isinstance(line, dict) or not line.get("kind") or not _is_int(line.get("amount_minor")):
                problems.append(f"debits[{i}].lines[{j}] lacks kind or amount_minor")
                lines_ok = False
            else:
                lines_sum += line["amount_minor"]
        if not _is_int(debit.get("total_minor")):
            problems.append(f"debits[{i}].total_minor is missing")
        else:
            total += debit["total_minor"]
            # Every line kind is money leaving that account: the bank sums them all into the
            # debit's total (none is informational), so a mismatch is the same defect.
            if lines and lines_ok and debit["total_minor"] != lines_sum:
                problems.append(
                    f"debits[{i}].total_minor {debit['total_minor']} is not the sum of its lines ({lines_sum})"
                )
    debits_total = quote.get("debits_total_minor")
    if not _is_int(debits_total):
        problems.append("debits_total_minor is missing")
    elif debits and not problems and debits_total != total:
        problems.append(f"debits_total_minor {debits_total} is not the sum of debits ({total})")
    if quote.get("fee_source") not in FEE_SOURCES:
        problems.append("fee_source is missing")
    return problems


def deferred_quote_of(response_data: Any) -> Any:
    """The ``deferred_quote`` of a refusal body: top level, else under ``detail`` (the
    transitional envelope shape, as ``exceptions._parse_envelope`` reads it); ``None``
    when there is none or the body is not an object."""
    if not isinstance(response_data, dict):
        return None
    if "deferred_quote" in response_data:
        return response_data["deferred_quote"]
    detail = response_data.get("detail")
    return detail.get("deferred_quote") if isinstance(detail, dict) else None


def require_quote_breakdown(quote: Any, *, where: str = "quote") -> dict[str, Any]:
    """``quote`` unchanged, or :class:`QuoteBreakdownMissingError` naming what is missing."""
    problems = breakdown_problems(quote)
    if problems:
        raise QuoteBreakdownMissingError(where, problems)
    return quote


__all__ = ["breakdown_problems", "deferred_quote_of", "require_quote_breakdown"]
