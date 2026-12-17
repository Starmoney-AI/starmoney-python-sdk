"""SDK unit tests — WebhookEvent catalog + typed payloads (PR #101 bump).

Drift guard: these constants are a hand-synced mirror of
``app/core/events/types.py`` (``EVENT_CONFIGS``, ``can_broadcast=True``) in
the starmoney-bank-service monorepo. This SDK is published standalone (no
import of the server package is possible once split into
``Starmoney-AI/starmoney-python-sdk``), so the comparison here is against the
literal wire strings copied from the server catalog at bump time — not a
live cross-repo import. If the server catalog changes, this file must be
updated by hand in the same PR that bumps the SDK.
"""

from __future__ import annotations

from starmoney.webhooks import (
    DeferredTransferSentPayload,
    PaymentFeeRefundedPayload,
    PaymentReversedPayload,
    PaymentReceivedPayload,
    WebhookEvent,
    WebhookMetadata,
)

# ---------------------------------------------------------------------------
# The two new events (transfer-notifications work, PR #101) — exact literal
# strings the server emits (docs/WEBHOOK_EVENTS.md §5 / app/core/events/types.py).
# ---------------------------------------------------------------------------


def test_deferred_transfer_sent_matches_server_string():
    assert WebhookEvent.DEFERRED_TRANSFER_SENT == "deferred_transfer.sent"
    assert WebhookEvent.DEFERRED_TRANSFER_SENT.value == "deferred_transfer.sent"


def test_payment_received_matches_server_string():
    assert WebhookEvent.PAYMENT_RECEIVED == "payment.received"
    assert WebhookEvent.PAYMENT_RECEIVED.value == "payment.received"


def test_webhook_event_members_are_plain_strings():
    """WebhookEvent members must drop straight into a JSON request body."""
    assert isinstance(WebhookEvent.PAYMENT_RECEIVED, str)
    assert isinstance(WebhookEvent.DEFERRED_TRANSFER_SENT, str)


# ---------------------------------------------------------------------------
# Full broadcastable catalog drift check (23 events, 5 domains — see
# docs/WEBHOOK_EVENTS.md §5 in the monorepo).
# ---------------------------------------------------------------------------

_EXPECTED_BROADCASTABLE_EVENTS = {
    # Payment lifecycle
    "payment.initiated",
    "payment.accepted",
    "payment.completed",
    "payment.failed",
    "payment.cancelled",
    "payment.expired",
    # Fee refund
    "payment.fee_refunded",
    # Principal returned
    "payment.reversed",
    # UP3 Mandate audit
    "payment.mandate.submitted",
    "payment.mandate.settled",
    "payment.mandate.rejected",
    "payment.mandate.failed",
    # Deferred transfer
    "deferred_transfer.sent",
    "deferred_transfer.settled",  # deprecated in 0.1.22, still subscribable
    "deferred_transfer.expired",
    "deferred_transfer.cancelled",
    "deferred_transfer.failed",
    # Account lifecycle (ADR-002)
    "account.opened",
    "account.kyc.verified",
    "account.kyc.review_required",
    # Profile (0.3.96)
    "profile.updated",
    "profile.email_changed",
    # Inbound credit
    "payment.received",
    # Beneficiaries by phone (B-27)
    "beneficiary.added",
    "beneficiary_request.expired",
}


def test_webhook_event_catalog_matches_server_broadcastable_set():
    actual = {member.value for member in WebhookEvent}
    assert actual == _EXPECTED_BROADCASTABLE_EVENTS
    assert len(_EXPECTED_BROADCASTABLE_EVENTS) == 25


# ---------------------------------------------------------------------------
# Typed payloads accept a realistic delivered body (structural — TypedDict
# does no runtime validation, but this exercises the exact key set a
# consumer would parse off the wire).
# ---------------------------------------------------------------------------


def test_deferred_transfer_sent_payload_accepts_realistic_body():
    body: DeferredTransferSentPayload = {
        "event_type": "deferred_transfer.sent",
        "timestamp": "2026-08-27T10:00:00Z",
        "correlation_id": "corr-1",
        "transaction_id": "dt-notify-001",
        "client_transaction_id": "ctid-notify-001",
        "user_id": "user-alice",
        "created_by_service": "whatsapp-chatbot",
        "recipient_handle": "+22170000001",
        "amount_minor": 5_000,
        "currency": "XOF",
        "sender_display_name": "Alice",
        "notification_copy": "Alice sent you 5,000 XOF — open to receive",
        "client_reference": "bot_557712",
        "metadata": {
            "service": "starmoney-bank-service",
            "version": "1.0.0",
            "subscription_id": "sub-1",
        },
    }

    assert body["event_type"] == WebhookEvent.DEFERRED_TRANSFER_SENT
    assert body["recipient_handle"] == "+22170000001"
    assert body["amount_minor"] == 5_000
    assert "balance" not in body
    assert "wallet" not in {k.lower() for k in body}


def test_deferred_transfer_sent_payload_omits_optional_client_reference():
    body: DeferredTransferSentPayload = {
        "event_type": "deferred_transfer.sent",
        "timestamp": "2026-08-27T10:00:00Z",
        "correlation_id": "corr-2",
        "transaction_id": "dt-notify-002",
        "client_transaction_id": "ctid-notify-002",
        "user_id": "user-bob",
        "created_by_service": "adita",
        "recipient_handle": "+22170000002",
        "amount_minor": 1_000,
        "currency": "XOF",
        "sender_display_name": "Bob",
        "notification_copy": "Bob sent you 1,000 XOF — open to receive",
        "metadata": {
            "service": "starmoney-bank-service",
            "version": "1.0.0",
            "subscription_id": "sub-2",
        },
    }

    assert "client_reference" not in body


def test_payment_received_payload_accepts_realistic_body():
    """Matches the frozen example in docs/WEBHOOK_EVENTS.md §5."""
    body: PaymentReceivedPayload = {
        "event_type": "payment.received",
        "timestamp": "2026-08-27T10:00:00Z",
        "correlation_id": "corr-3",
        "transaction_id": "corr-3",
        "client_transaction_id": None,
        "user_id": "user-fatou",
        "created_by_service": "adita",
        "account_reference": "SN12Kx…xx754",
        "amount_minor": 500_000,
        "currency": "XOF",
        "source": "eucalyptus",
        "source_bank_code": "BDK",
        "value_date": "2026-08-27",
        "sender_name": None,
        "source_bank_name": "SOCIETE GENERALE SENEGAL",
        "client_reference": "bot_557712",
        "metadata": {
            "service": "starmoney-bank-service",
            "version": "1.0.0",
            "subscription_id": "sub-3",
        },
    }

    assert body["event_type"] == WebhookEvent.PAYMENT_RECEIVED
    assert body["client_transaction_id"] is None
    assert "x" in body["account_reference"]  # masked, never the full IBAN/RIB
    assert "balance" not in body


def test_payment_received_payload_omits_optional_client_reference():
    body: PaymentReceivedPayload = {
        "event_type": "payment.received",
        "timestamp": "2026-08-27T10:00:00Z",
        "correlation_id": "corr-4",
        "transaction_id": "corr-4",
        "client_transaction_id": None,
        "user_id": "user-fatou",
        "created_by_service": "adita",
        "account_reference": "SN12Kx…xx754",
        "amount_minor": 500_000,
        "currency": "XOF",
        "source": "eucalyptus",
        "source_bank_code": "BDK",
        "value_date": "2026-08-27",
        "metadata": {
            "service": "starmoney-bank-service",
            "version": "1.0.0",
            "subscription_id": "sub-4",
        },
    }

    assert "client_reference" not in body


def test_webhook_metadata_shape():
    meta: WebhookMetadata = {
        "service": "starmoney-bank-service",
        "version": "1.0.0",
        "subscription_id": "sub-5",
    }
    assert set(meta.keys()) == {"service", "version", "subscription_id"}


def test_payment_fee_refunded_matches_server_string():
    assert WebhookEvent.PAYMENT_FEE_REFUNDED == "payment.fee_refunded"


def test_payment_fee_refunded_payload_accepts_realistic_body():
    # Awa's 50 000 F RTGS send: BDK accepted, refused an hour later; the 1 000 F
    # fee came back.
    body: PaymentFeeRefundedPayload = {
        "event_type": "payment.fee_refunded",
        "timestamp": "2026-11-01T11:05:00",
        "correlation_id": "0f3c2d1e-9b8a-4c7d-8e6f-5a4b3c2d1e0f",
        "transaction_id": "7d7d7d7d-0000-4000-8000-000000000001",
        "client_transaction_id": "ctid-awa-1",
        "sm_reference": "SM-7KQ4X-9TDB2",
        "customer_reference": "SM-7KQ4X-9TDB2",
        "user_id": "user-awa",
        "created_by_service": "adita",
        "fee_lines": [{"code": "bank_fee", "amount_minor": 1000}],
        "fee_total_minor": 1000,
        "refunded_at": "2026-11-01T11:05:00",
        "metadata": {"service": "starmoney-bank-service", "version": "1.0.0", "subscription_id": "s"},
    }
    assert body["fee_total_minor"] == sum(line["amount_minor"] for line in body["fee_lines"])


def test_payment_reversed_matches_server_string():
    assert WebhookEvent.PAYMENT_REVERSED == "payment.reversed"


def test_payment_reversed_payload_accepts_realistic_body():
    # Awa's 50 000 F RTGS send: refused after acceptance, the 2 500 F fee came back
    # first (payment.fee_refunded), then BDK returned the 50 000 F.
    body: PaymentReversedPayload = {
        "event_type": "payment.reversed",
        "timestamp": "2026-11-03T09:00:00",
        "correlation_id": "0f3c2d1e-9b8a-4c7d-8e6f-5a4b3c2d1e0f",
        "transaction_id": "7d7d7d7d-0000-4000-8000-000000000001",
        "client_transaction_id": "ctid-awa-1",
        "sm_reference": "SM-7KQ4X-9TDB2",
        "customer_reference": "SM-7KQ4X-9TDB2",
        "user_id": "user-awa",
        "created_by_service": "adita",
        "currency": "XOF",
        "prior_status": "failed",
        "reason": "rail_rejected_after_acceptance",
        "amount_minor": 50000,
        "fee_returned_minor": 0,
        "fee_refunded_earlier": True,
        "returned_at": "2026-11-03T09:00:00",
        "metadata": {"service": "starmoney-bank-service", "version": "1.0.0", "subscription_id": "s"},
    }
    assert body["fee_refunded_earlier"] and body["fee_returned_minor"] == 0
    assert "balance" not in body


def test_funds_outcome_has_the_returned_value():
    from typing import get_args

    from starmoney import FundsOutcome

    assert set(get_args(FundsOutcome)) == {"not_debited", "debited_under_review", "returned"}
