"""SDK unit tests — payments.quote (transfer routes, PR-A)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from starmoney import QuoteBreakdownMissingError, breakdown_problems
from starmoney.exceptions import ValidationError
from starmoney.resources.payments import PaymentsResource

# 100 F RTGS to Ecobank from a linked BDK account, StarMoney 1 % taken from the
# StarMoney account (stage, grid v7, 1 Dec 2026): linked 2 600 + starmoney 1 = 2 601.
BREAKDOWN = {
    "debits": [
        {"account": "linked", "institution": "bdk", "link_id": None, "total_minor": 2600,
         "lines": [{"kind": "amount", "amount_minor": 100, "collected_by": None},
                   {"kind": "bank_fee", "amount_minor": 2500, "collected_by": "bdk"}]},
        {"account": "starmoney", "institution": None, "link_id": None, "total_minor": 1,
         "lines": [{"kind": "starmoney_fee", "amount_minor": 1, "collected_by": "starmoney"}]},
    ],
    "debits_total_minor": 2601,
    "fee_source": "starmoney",
}


def _quote_http(payload: dict):
    http = MagicMock()
    response = MagicMock()
    response.json.return_value = payload
    http.post = AsyncMock(return_value=response)
    return http


@pytest.mark.asyncio
async def test_quote_posts_the_identifier_and_amount():
    http = MagicMock()
    response = MagicMock()
    response.json.return_value = {
        "quote": {"id": "q1", "digest": "ab", "digest_alg": "sha256-jcs-v1"}, **BREAKDOWN
    }
    http.post = AsyncMock(return_value=response)

    out = await PaymentsResource(http).quote(
        "user-1", beneficiary_type="msisdn", beneficiary_value="+221771234567", amount_minor=15000
    )

    http.post.assert_awaited_once_with(
        "/payments/quotes",
        json={
            "beneficiary": {"type": "msisdn", "value": "+221771234567"},
            "amount_minor": 15000,
            "currency": "XOF",
        },
        user_id="user-1",
    )
    assert out["quote"]["id"] == "q1"


@pytest.mark.asyncio
async def test_quote_sends_the_account_the_customer_picked():
    """B-110: the paying account is the customer's pick; omitted = not sent."""
    http = MagicMock()
    response = MagicMock()
    response.json.return_value = {"quote": {"id": "q1"}, "funding_rail": "bdk", **BREAKDOWN}
    http.post = AsyncMock(return_value=response)

    await PaymentsResource(http).quote(
        "user-1",
        beneficiary_type="iban",
        beneficiary_value="SN17SN0100152000025690007546",
        amount_minor=50000,
        funding_rail="bdk",
    )

    assert http.post.await_args.kwargs["json"]["funding_rail"] == "bdk"


@pytest.mark.asyncio
async def test_send_with_quote_id_posts_the_quote_and_nothing_it_does_not_know():
    """Confirm by quote (0.3.0): amount / IBAN come from the quote server-side,
    so the SDK sends only what the caller gave."""
    http = MagicMock()
    response = MagicMock()
    response.json.return_value = {"transaction_id": "t1", "quote_id": "q1", "fee_total_minor": 2500}
    http.post = AsyncMock(return_value=response)

    out = await PaymentsResource(http).send(
        "user-1", client_transaction_id="c1", quote_id="q1", beneficiary_name="Moussa N."
    )

    http.post.assert_awaited_once_with(
        "/payments",
        json={
            "currency": "XOF",
            "client_transaction_id": "c1",
            "beneficiary_name": "Moussa N.",
            "quote_id": "q1",
        },
        user_id="user-1",
    )
    assert out["fee_total_minor"] == 2500


@pytest.mark.asyncio
async def test_send_without_quote_id_still_requires_the_legacy_body():
    http = MagicMock()
    http.post = AsyncMock()
    with pytest.raises(ValueError, match="Without quote_id these are required: amount, beneficiary_iban"):
        await PaymentsResource(http).send(
            "user-1", client_transaction_id="c1", beneficiary_name="X", description="d"
        )
    http.post.assert_not_awaited()


# 0.3.85 (owner, 2 Dec 2026): «No fall backs, if the bank sends us a quote, it must have a
# breakdown AND a total. All the time.»


@pytest.mark.asyncio
async def test_a_complete_quote_comes_back_unchanged():
    payload = {"quote": {"id": "q1"}, **BREAKDOWN}
    out = await PaymentsResource(_quote_http(payload)).quote(
        "u1", beneficiary_type="iban", beneficiary_value="SN17SN0100152000025690007546",
        amount_minor=100, funding_rail="bdk",
    )
    assert out is payload
    assert out["debits_total_minor"] == 2601


@pytest.mark.parametrize(
    "drop, problem",
    [
        ("debits", "debits is missing or empty"),
        ("debits_total_minor", "debits_total_minor is missing"),
        ("fee_source", "fee_source is missing"),
    ],
)
@pytest.mark.asyncio
async def test_a_quote_missing_any_part_raises_instead_of_returning(drop, problem):
    payload = {"quote": {"id": "q1"}, **BREAKDOWN}
    payload.pop(drop)
    with pytest.raises(QuoteBreakdownMissingError) as exc_info:
        await PaymentsResource(_quote_http(payload)).quote(
            "u1", beneficiary_type="iban", beneficiary_value="SN…", amount_minor=100
        )
    assert exc_info.value.where == "quote"
    assert problem in exc_info.value.problems


@pytest.mark.parametrize(
    "patch, problem",
    [
        ({"debits": None}, "debits is missing or empty"),
        ({"debits": []}, "debits is missing or empty"),
        ({"debits_total_minor": None}, "debits_total_minor is missing"),
        ({"debits_total_minor": 2600}, "debits_total_minor 2600 is not the sum of debits (2601)"),
        ({"fee_source": "elsewhere"}, "fee_source is missing"),
    ],
)
def test_null_empty_or_inconsistent_parts_are_problems(patch, problem):
    assert problem in breakdown_problems({**BREAKDOWN, **patch})


def test_a_debit_whose_lines_do_not_add_up_to_its_total_is_a_problem():
    debits = [dict(BREAKDOWN["debits"][0], total_minor=2500), BREAKDOWN["debits"][1]]
    problems = breakdown_problems({**BREAKDOWN, "debits": debits, "debits_total_minor": 2501})
    assert problems == ["debits[0].total_minor 2500 is not the sum of its lines (2600)"]


def test_a_debit_without_lines_is_a_problem():
    debits = [dict(BREAKDOWN["debits"][0], lines=[]), BREAKDOWN["debits"][1]]
    assert breakdown_problems({**BREAKDOWN, "debits": debits}) == ["debits[0].lines is missing or empty"]


def test_a_free_top_up_is_one_debit_with_one_amount_line():
    """«Alimenter mon compte» from the linked BDK account: free, nothing else leaves."""
    top_up = {
        "debits": [{"account": "linked", "institution": "bdk", "link_id": None, "total_minor": 50_000,
                    "lines": [{"kind": "amount", "amount_minor": 50_000, "collected_by": None}]}],
        "debits_total_minor": 50_000,
        "fee_source": "paying_account",
    }
    assert breakdown_problems(top_up) == []


def _refusal(deferred_quote):
    error = ValidationError(
        422, "m", {"error_code": "RECIPIENT_HAS_NO_ACCOUNT", "kind": "state", "message": "m",
                   **({"deferred_quote": deferred_quote} if deferred_quote is not None else {})}
    )
    http = MagicMock()
    http.post = AsyncMock(side_effect=error)
    return http, error


@pytest.mark.asyncio
async def test_a_deferred_quote_without_its_breakdown_raises():
    http, _ = _refusal({"id": "dq1", "digest": "ab", "debits_total_minor": 2601})
    with pytest.raises(QuoteBreakdownMissingError) as exc_info:
        await PaymentsResource(http).quote(
            "u1", beneficiary_type="msisdn", beneficiary_value="+221771234567", amount_minor=100
        )
    assert exc_info.value.where == "deferred_quote"


@pytest.mark.asyncio
async def test_a_complete_deferred_quote_or_none_keeps_the_refusal():
    for deferred_quote in ({"id": "dq1", "digest": "ab", **BREAKDOWN}, None):
        http, error = _refusal(deferred_quote)
        with pytest.raises(ValidationError) as exc_info:
            await PaymentsResource(http).quote(
                "u1", beneficiary_type="msisdn", beneficiary_value="+221771234567", amount_minor=100
            )
        assert exc_info.value is error


@pytest.mark.asyncio
async def test_a_deferred_quote_nested_under_detail_is_checked_too():
    error = ValidationError(
        422, "m", {"detail": {"error_code": "RECIPIENT_HAS_NO_ACCOUNT", "message": "m",
                              "deferred_quote": {"id": "dq1", "digest": "ab"}}}
    )
    http = MagicMock()
    http.post = AsyncMock(side_effect=error)
    with pytest.raises(QuoteBreakdownMissingError) as exc_info:
        await PaymentsResource(http).quote(
            "u1", beneficiary_type="msisdn", beneficiary_value="+221771234567", amount_minor=100
        )
    assert exc_info.value.where == "deferred_quote"


def test_a_body_that_is_not_an_object_has_no_deferred_quote():
    from starmoney import deferred_quote_of

    assert deferred_quote_of(["not", "an", "object"]) is None
    assert deferred_quote_of({"detail": "text"}) is None
