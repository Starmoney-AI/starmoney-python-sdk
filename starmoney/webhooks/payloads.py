"""StarMoney SDK - Typed Webhook Payloads

TypedDicts for delivered webhook bodies (deferred transfers, payment.*,
payment.received, account.*). These describe the **flat** delivery envelope built by
``WebhookDeliveryService._create_webhook_payload`` on the server — there is
no nested ``data`` key; event-specific fields sit alongside ``event_type``,
``timestamp``, and ``correlation_id`` at the top level:

    {
      "event_type": "...",
      "timestamp": "...",
      "correlation_id": "...",
      <event-specific fields>,
      "metadata": {"service": "...", "version": "...", "subscription_id": "..."}
    }

These are structural types for editor/type-checker help — StarMoney does not
validate incoming JSON against them at runtime; verify the HMAC signature
first (``WebhookValidator``), then treat the parsed dict as one of these
shapes.
"""

from __future__ import annotations

from typing import Literal, NotRequired, Optional, TypedDict

# Fee grid v2 (0.3.22, owner rulings 11 Nov 2026). ``segment`` is the pricing segment
# of the send (today every send is ``p2p``: 1 %, no minimum; ``b2c`` / ``b2b`` /
# ``marketplace`` are placeholders priced like ``p2p`` until the owner rules).
# ``funding_rail`` is who pays: the sender's StarMoney vIBAN (``viban``) or their
# linked BDK account (``bdk``).
FeeSegment = Literal["p2p", "b2c", "b2b", "marketplace"]
FundingRail = Literal["viban", "bdk"]


# Fee-from-StarMoney (0.3.63): one entry of ``debits[]`` per account that is debited
# for a send, and the lines that make up that account's total. The bank computes
# every figure from the grid; a consumer renders ``debits[]`` and never computes.
DebitAccount = Literal["linked", "starmoney"]

# ``amount`` the principal; ``bank_fee`` the rail fee of the linked account's bank
# (RTGS 2 500 F, collected by that bank); ``starmoney_fee`` StarMoney's fee;
# ``rtgs_fee`` the fixed RTGS part of a StarMoney-funded send to an external bank,
# collected by StarMoney. Closed vocabulary, never renamed; new kinds are additive.
DebitLineKind = Literal["amount", "bank_fee", "starmoney_fee", "rtgs_fee"]

# Who takes the line: ``None`` for the principal, else the institution id
# (``"bdk"``) or ``"starmoney"``.
DebitLineCollectedBy = Optional[str]

# Where StarMoney's fee comes from: ``"starmoney"`` = the customer's StarMoney
# vIBAN (the paying account is a linked account); ``"paying_account"`` = the
# paying account itself.
FeeSource = Literal["starmoney", "paying_account"]


class DebitLine(TypedDict):
    kind: DebitLineKind
    amount_minor: int
    collected_by: DebitLineCollectedBy


class Debit(TypedDict):
    """One account debited for a send. ``total_minor`` = the sum of ``lines``.
    The ``debits[]`` entry of the PAYING account has ``total_minor ==
    total_debit_minor``. ``institution`` and ``link_id`` are set when
    ``account == "linked"``."""

    account: DebitAccount
    total_minor: int
    lines: list[DebitLine]
    institution: NotRequired[str]
    link_id: NotRequired[str]


class FeeLine(TypedDict):
    """The fee line on every ``payment.*`` webhook of a quote-confirmed send
    (transfer routes, 0.3.0) and on the ``POST /v1/payments`` /
    ``GET /v1/payments/status/...`` responses. Absent on a legacy send (no
    quote). ``amount`` on the event stays the principal.

    Since 0.3.22 (fee grid v2) the legs depend on who funds the send:

    * ``funding_rail == "viban"``: ``fees_minor == {"orchestrator": 1 %, "bank": 0}``;
      StarMoney absorbs the RTGS cost (it is never on the wire).
      ``total_debit_minor`` = amount + the orchestrator fee.
    * ``funding_rail == "bdk"``: over RTGS ``fees_minor == {"orchestrator": 1 %,
      "bank": 2500}`` (BDK takes the 2 500 F from the linked account itself, so the
      total fee is 2 500 + the %); ``total_debit_minor`` = amount + the bank leg,
      the 1 % is accrued and billed later.

    ``total_debit_minor`` is what leaves the PAYING account with this send;
    ``fee_total_minor`` is always the sum of both legs."""

    quote_id: str
    settlement_rail: str  # "bdk.internal" | "bdk.rtgs"
    fees_minor: dict[str, int]  # {"orchestrator": 500, "bank": 0}
    fee_total_minor: int
    total_debit_minor: int
    fee_grid_version: int
    segment: FeeSegment
    funding_rail: FundingRail
    # Fee-from-StarMoney (0.3.63), additive. The per-account breakdown and where
    # StarMoney's fee is taken; absent from a bank older than 0.3.63.
    # ``fee_total_minor`` keeps its meaning (the sum of every fee line).
    debits: NotRequired[list[Debit]]
    # 0.3.84 (owner, 1 Dec 2026), additive: the sum of every ``debits[].total_minor``,
    # what leaves ALL the customer's accounts. Display it; never add the debits up.
    # 0.3.86: when ``fee_known`` is False, do NOT show it (nor a fee line): it is the
    # amount alone, and the bank took a fee that was never recorded. Show the amount.
    debits_total_minor: NotRequired[int]
    fee_source: NotRequired[FeeSource]


# ``funds`` on ``payment.failed`` (B-49, 0.3.0) — closed vocabulary, never
# renamed: the sender's money was not taken, or it was and the books are
# under review. One generic failed push per payment (decision D25).
# ``returned`` (B-75) is read-side only (``payments.get_status`` and an
# ``already_failed`` retry): the bank returned the principal of a refused send
# and ``payment.reversed`` was sent; ``payment.failed`` itself never carries it.
FundsOutcome = Literal["not_debited", "debited_under_review", "returned"]

# ``fee_refund`` on a ``payment.failed`` reported by BDK's callback: the bank
# refused AFTER accepting a quoted vIBAN send, so the fee that was posted with
# the debit is being refunded automatically. ``payment.fee_refunded`` follows
# once the ledger has posted it. Absent when no refund was queued. Closed
# vocabulary; never renamed.
FeeRefundMarker = Literal["pending"]

# B-91 (0.3.17): why a payment failed, one closed word decided by the bank (see
# docs/ERRORS.md "payment.failed reasons"). Never renamed; a new BDK refusal is
# ``bank_refused_other`` (with ``bank_message``) until it earns its own value.
PaymentFailureReason = Literal[
    "payee_name_too_long",
    "payee_account_invalid",
    "insufficient_funds",
    "rail_not_linked",
    "bank_unreachable",
    "bank_refused_other",
    "technical",
    # 0.3.63: the send is paid from a linked account and StarMoney's fee is taken
    # from the StarMoney vIBAN, which could not cover it when the send was about to
    # leave. ``funds`` is ``not_debited``; the linked account was never called.
    "fee_funds_insufficient",
]


class FeeRefundLine(TypedDict):
    """One refunded fee line on ``payment.fee_refunded`` — the same
    ``{code, amount_minor}`` the debit carried (``bank_fee`` / ``orchestrator_fee``)."""

    code: str
    amount_minor: int


class WebhookMetadata(TypedDict):
    """The ``metadata`` sub-object present on every delivered webhook."""

    service: str
    version: str
    subscription_id: str


class _DeferredTransferSentPayloadRequired(TypedDict):
    event_type: str  # always "deferred_transfer.sent"
    timestamp: str
    correlation_id: str
    transaction_id: str  # the deferred_transfer_id
    client_transaction_id: str
    sm_reference: str  # StarMoney's reference for the customer to quote (0.3.0) — read this one
    customer_reference: str  # the same value under its 0.2.2 name; deprecated, dropped in 0.4.0
    user_id: str  # sender_user_id
    created_by_service: str
    recipient_handle: str
    amount_minor: int
    currency: str
    sender_display_name: str
    notification_copy: str
    # Bank B-54: the sender's own wording for the send. Always present on the
    # wire; the wording given on the deferred send, None when none. Read with
    # ``.get()`` against a bank older than B-54.
    description: Optional[str]
    # Bank B-117: the instant the recipient must have claimed by (ISO-8601 UTC,
    # e.g. "2026-11-19T10:15:00Z"); None for a transfer without a deadline. Always
    # present from bank 0.3.55: read with ``.get()`` against an older bank.
    expires_at: Optional[str]
    # Fee-from-StarMoney (0.3.64): what leaves each account with this transfer, and
    # where StarMoney's fee is taken from (a transfer funded from a linked account
    # has it taken from the sender's StarMoney vIBAN when it executes). ``None`` on a
    # transfer sent without a quote. Always present from bank 0.3.64: read with
    # ``.get()`` against an older bank.
    debits: Optional[list[Debit]]
    # 0.3.84 (owner, 1 Dec 2026), additive: the sum of every ``debits[].total_minor``,
    # what leaves ALL the customer's accounts. Display it; never add the debits up.
    # 0.3.86: when ``fee_known`` is False, do NOT show it (nor a fee line): it is the
    # amount alone, and the bank took a fee that was never recorded. Show the amount.
    debits_total_minor: Optional[int]
    fee_source: Optional[FeeSource]
    # 0.3.86 (owner, 2 Dec 2026): False only when a linked account paid without a quote
    # (its bank fee was never recorded): show the amount, no fee line, no total.
    fee_known: Optional[bool]
    metadata: WebhookMetadata


class DeferredTransferSentPayload(_DeferredTransferSentPayloadRequired, total=False):
    """Delivered body for :attr:`WebhookEvent.DEFERRED_TRANSFER_SENT`.

    Delivered only to the sending service (``created_by_service``-gated,
    SERVICE_PRIVATE). ``recipient_handle`` is the raw phone number — not
    masked, since delivery is already owner-only.
    """

    client_reference: str  # ADR-004: only present when the caller supplied one
    # 0.3.89 (owner, 15 Dec 2026): set by the bank at EVERY delivery attempt from the
    # transfer's / payment's live status. ``superseded`` true = the event announces a
    # state already left behind (only deferred_transfer.sent, payment.initiated,
    # payment.accepted can be): answer 200, do not notify the customer. Read with
    # ``.get("superseded", False)`` / ``.get("current_status")`` against an older bank.
    superseded: bool
    current_status: Optional[str]


class _PaymentReceivedPayloadRequired(TypedDict):
    event_type: str  # always "payment.received"
    timestamp: str
    correlation_id: str
    transaction_id: str  # internal correlation id; no transactions row exists for a credit
    client_transaction_id: None  # inbound credits have no client-supplied idempotency key
    sm_reference: str  # StarMoney's reference for the customer to quote (0.3.0) — read this one
    customer_reference: str  # the same value under its 0.2.2 name; deprecated, dropped in 0.4.0
    user_id: str
    created_by_service: str
    account_reference: str  # MASKED via mask_handle — never the full IBAN/RIB
    amount_minor: int
    currency: str
    source: str
    source_bank_code: str
    value_date: str
    # Who paid: the deferred-transfer sender's first name on a claim credit;
    # None when unknown (Eucalyptus virements carry no payer). Always present
    # (possibly null) since bank 0.1.17 / 0.1.18; required as of 0.1.21.
    sender_name: Optional[str]
    # The sending bank's name (e.g. "SOCIETE GENERALE SENEGAL"); None on an
    # internal deferred-transfer claim credit.
    source_bank_name: Optional[str]
    # Bank B-54: the inbound virement's motif (Eucalyptus ``libelle``), e.g.
    # «loyer» when Awa pays Moussa 5 000 XOF from another bank. Always present on
    # the wire, None when the credit carried none (a claim credit). Read with
    # ``.get()`` against a bank older than B-54.
    motif: Optional[str]
    # Bank B-79: the RECIPIENT's own active saved payee for the sender and its
    # current name, e.g. the «Djo» the recipient saved for a sender whose own
    # name is «Souleymane». Always present on the wire, None when the sender is
    # unknown, matches no saved payee, or matches more than one. Read with
    # ``.get()`` against a bank older than B-79.
    sender_payee_id: Optional[str]
    sender_payee_name: Optional[str]
    # Bank B-52 (0.3.20): who paid, IN FULL, so the recipient can save them
    # («Enregistrer»): the in-network sender's phone (E.164, e.g. "+221771234567")
    # and the account they paid from (their vIBAN or linked BDK IBAN). Always
    # present on the wire, both None for an outside payer (another bank names
    # no payer). Read with ``.get()`` against a bank older than 0.3.20.
    sender_phone: Optional[str]
    sender_iban: Optional[str]
    # Bank B-113 (0.3.52): the payer is the holder credited, e.g. Awa's top-up
    # from her linked BDK account lands on her vIBAN; False for every other
    # credit. Always present on the wire; read with ``.get(..., False)`` against
    # a bank older than 0.3.52.
    own_account_transfer: bool
    metadata: WebhookMetadata


class PaymentReceivedPayload(_PaymentReceivedPayloadRequired, total=False):
    """Delivered body for :attr:`WebhookEvent.PAYMENT_RECEIVED`.

    Delivered to the credited account's owning service (``created_by_service``
    -gated, USER_PRIVATE). No ``balance`` field, ever — a transaction-log
    notification, never a derived balance push.
    """

    client_reference: str  # ADR-004: only present when the caller supplied one
    # 0.3.89 (owner, 15 Dec 2026): set by the bank at EVERY delivery attempt from the
    # transfer's / payment's live status. ``superseded`` true = the event announces a
    # state already left behind (only deferred_transfer.sent, payment.initiated,
    # payment.accepted can be): answer 200, do not notify the customer. Read with
    # ``.get("superseded", False)`` / ``.get("current_status")`` against an older bank.
    superseded: bool
    current_status: Optional[str]


class _DeferredTransferSettledPayloadRequired(TypedDict):
    event_type: str  # always "deferred_transfer.settled"
    timestamp: str
    correlation_id: str
    transaction_id: str  # the deferred_transfer_id
    client_transaction_id: str
    sm_reference: str  # StarMoney's reference for the customer to quote (0.3.0) — read this one
    customer_reference: str  # the same value under its 0.2.2 name; deprecated, dropped in 0.4.0
    user_id: str  # the SENDER's user id ("" before 0.1.21 / bank S-35)
    created_by_service: str
    amount_minor: int
    currency: str
    sender_account_reference: str
    recipient_account_reference: str
    recipient_handle: Optional[str]  # the handle the sender addressed
    recipient_display_name: Optional[str]  # the recipient's first name
    recipient_user_id: Optional[str]
    # Bank B-54: the sender's own wording (as on ``.sent``); always present, None
    # when the sender gave none. Read with ``.get()`` against a bank older than B-54.
    description: Optional[str]
    metadata: WebhookMetadata


class DeferredTransferSettledPayload(_DeferredTransferSettledPayloadRequired, total=False):
    """Delivered body for :attr:`WebhookEvent.DEFERRED_TRANSFER_SETTLED`.

    Delivered only to the SENDING service (``created_by_service``-gated,
    SERVICE_PRIVATE). As of 0.1.22 it means SENT: BDK accepted the virement and
    the sender was debited. The recipient's credit arrives separately, when BDK
    reports it, as the recipient's own ``payment.received`` — StarMoney never
    settles internally.
    """

    client_reference: str  # ADR-004: only present when the caller supplied one
    # 0.3.89 (owner, 15 Dec 2026): set by the bank at EVERY delivery attempt from the
    # transfer's / payment's live status. ``superseded`` true = the event announces a
    # state already left behind (only deferred_transfer.sent, payment.initiated,
    # payment.accepted can be): answer 200, do not notify the customer. Read with
    # ``.get("superseded", False)`` / ``.get("current_status")`` against an older bank.
    superseded: bool
    current_status: Optional[str]


class _DeferredTransferClosedPayloadRequired(TypedDict):
    event_type: str  # "deferred_transfer.expired" | "deferred_transfer.cancelled"
    timestamp: str
    correlation_id: str
    transaction_id: str  # the deferred_transfer_id
    client_transaction_id: str
    user_id: str  # the SENDER's user id
    created_by_service: str
    amount_minor: int
    currency: str
    # expired: "not_claimed" | "recipient_kyc_incomplete";
    # cancelled: "cancelled_by_sender" | "link_unlinked" (W-310)
    reason_code: str
    recipient_handle: str
    recipient_user_id: Optional[str]  # set once the recipient claimed
    sm_reference: str  # StarMoney's reference for the customer to quote (0.3.0) — read this one
    customer_reference: str  # the same value under its 0.2.2 name; deprecated, dropped in 0.4.0
    metadata: WebhookMetadata


class DeferredTransferClosedPayload(_DeferredTransferClosedPayloadRequired, total=False):
    """Delivered body for :attr:`WebhookEvent.DEFERRED_TRANSFER_EXPIRED` and
    :attr:`WebhookEvent.DEFERRED_TRANSFER_CANCELLED`.

    The transfer closed unpaid and its hold was released: the money is back
    with the sender. Delivered to the sending service (``user_id`` = sender).
    A settle that fails AFTER the claim is not reported here — it is an
    ordinary payment and ends as ``payment.failed`` with ``deferred_transfer_id``.
    """

    client_reference: str  # ADR-004: only present when the caller supplied one
    # 0.3.89 (owner, 15 Dec 2026): set by the bank at EVERY delivery attempt from the
    # transfer's / payment's live status. ``superseded`` true = the event announces a
    # state already left behind (only deferred_transfer.sent, payment.initiated,
    # payment.accepted can be): answer 200, do not notify the customer. Read with
    # ``.get("superseded", False)`` / ``.get("current_status")`` against an older bank.
    superseded: bool
    current_status: Optional[str]


DeferredTransferExpiredPayload = DeferredTransferClosedPayload
DeferredTransferCancelledPayload = DeferredTransferClosedPayload


class _DeferredTransferFailedPayloadRequired(_DeferredTransferClosedPayloadRequired):
    failed_at: str  # ISO-8601 UTC, when the transfer ended failed


class DeferredTransferFailedPayload(_DeferredTransferFailedPayloadRequired, total=False):
    """Delivered body for :attr:`WebhookEvent.DEFERRED_TRANSFER_FAILED` (bank B-40).

    A pull-funded transfer ended ``failed`` after the claim: nothing was taken
    from the sender and nothing is retried. The sender's own ``payment.failed``
    (``funds=not_debited``) arrives separately; this one goes to the sending
    service so it can tell the recipient (``recipient_handle``).
    ``reason_code``: ``bdk_refused`` | ``payment_failed`` | ``fee_funds_insufficient``
    (0.3.64, additive: the sender's StarMoney account could not cover StarMoney's fee when
    the recipient claimed; the bank was never called).
    """

    client_reference: str  # ADR-004: only present when the caller supplied one
    # Additive: StarMoney's fee (XOF minor units) for this transfer, only when that fee was to
    # come from the sender's StarMoney vIBAN (the same number as the ``starmoney_fee`` line of
    # the transfer's ``debits``). Absent otherwise: read with ``.get()``.
    starmoney_fee_minor: int
    # 0.3.89 (owner, 15 Dec 2026): set by the bank at EVERY delivery attempt from the
    # transfer's / payment's live status. ``superseded`` true = the event announces a
    # state already left behind (only deferred_transfer.sent, payment.initiated,
    # payment.accepted can be): answer 200, do not notify the customer. Read with
    # ``.get("superseded", False)`` / ``.get("current_status")`` against an older bank.
    superseded: bool
    current_status: Optional[str]


class _PaymentInitiatedPayloadRequired(TypedDict):
    event_type: str  # always "payment.initiated"
    timestamp: str
    correlation_id: str
    transaction_id: str
    client_transaction_id: str
    user_id: str  # the paying user
    created_by_service: str
    rail_transaction_id: str  # our BDK reference ("SM-…")
    idempotency_key: str
    amount: str  # whole XOF as a string
    currency: str
    beneficiary_iban: str
    beneficiary_name: str
    rail_name: str
    initiated_at: str
    # Bank B-54: the sender's own wording for the send («loyer»). Always present
    # on the wire; "Virement" when a quoted send had none; a deferred transfer's
    # settle payment carries the transfer's wording, None when none. Read with ``.get()`` against a bank older than B-54.
    description: Optional[str]
    sm_reference: str  # StarMoney's reference for the customer to quote (0.3.0) — read this one
    customer_reference: str  # the same value under its 0.2.2 name; deprecated, dropped in 0.4.0
    metadata: WebhookMetadata


class PaymentInitiatedPayload(_PaymentInitiatedPayloadRequired, total=False):
    """Delivered body for :attr:`WebhookEvent.PAYMENT_INITIATED`: BDK accepted
    the instruction (money is moving; the terminal outcome comes later)."""

    client_reference: str  # ADR-004: only present when the caller supplied one
    # Only on a deferred transfer's settle payment (0.1.22): the claimed
    # transfer this payment pays out. user_id / client_reference are the
    # original sender's.
    deferred_transfer_id: str
    # The fee line (transfer routes, 0.3.0): present only when the send confirmed
    # a quote (POST /v1/payments with quote_id); absent on a legacy send. Same
    # keys and meaning as :class:`FeeLine`.
    quote_id: str
    settlement_rail: str
    fees_minor: dict[str, int]
    fee_total_minor: int
    total_debit_minor: int
    # Fee-from-StarMoney (0.3.63), additive: see :class:`FeeLine`.
    debits: list[Debit]
    # 0.3.84 (owner, 1 Dec 2026), additive: the sum of every ``debits[].total_minor``,
    # what leaves ALL the customer's accounts. Display it; never add the debits up.
    # 0.3.86: when ``fee_known`` is False, do NOT show it (nor a fee line): it is the
    # amount alone, and the bank took a fee that was never recorded. Show the amount.
    debits_total_minor: int
    fee_source: FeeSource
    # 0.3.86 (owner, 2 Dec 2026): False only when a linked account paid without a quote
    # (its bank fee was never recorded): show the amount, no fee line, no total.
    fee_known: bool
    fee_grid_version: int
    # 0.3.22 (fee grid v2): which pricing segment and which rail paid for the send.
    segment: FeeSegment
    funding_rail: FundingRail
    # Bank B-113 (0.3.52): the credited account is the payer's own (a top-up from
    # a linked account to the vIBAN, a send to their own linked account); False
    # for a send to anyone else. Added at fan-out to every payment.* event, like
    # the fee line; read with ``.get(..., False)`` against an older bank.
    own_account_transfer: bool
    # #2591 (0.3.88): how the sender named the recipient, from the send's quote:
    # "iban" | "msisdn" (a phone number) | "beneficiary" (a saved payee); None
    # on a send confirmed without a quote. Added at fan-out like the fee line;
    # read with ``.get("beneficiary_type")`` against an older bank.
    beneficiary_type: Optional[str]
    # 0.3.89 (owner, 15 Dec 2026): set by the bank at EVERY delivery attempt from the
    # transfer's / payment's live status. ``superseded`` true = the event announces a
    # state already left behind (only deferred_transfer.sent, payment.initiated,
    # payment.accepted can be): answer 200, do not notify the customer. Read with
    # ``.get("superseded", False)`` / ``.get("current_status")`` against an older bank.
    superseded: bool
    current_status: Optional[str]


class _PaymentRailFailedPayloadRequired(TypedDict):
    event_type: str  # always "payment.failed"
    timestamp: str
    correlation_id: str
    transaction_id: str
    client_transaction_id: str
    user_id: str
    created_by_service: str
    status: str  # always "FAILED"
    error: str
    failure_stage: str
    rail_name: str
    permanent_failure: bool
    failed_at: str
    amount: str
    currency: str
    beneficiary_iban: str
    beneficiary_name: str
    description: str
    external_reference: Optional[str]
    sm_reference: str  # StarMoney's reference for the customer to quote (0.3.0) — read this one
    customer_reference: str  # the same value under its 0.2.2 name; deprecated, dropped in 0.4.0
    funds: FundsOutcome  # B-49: "not_debited" here, or "debited_under_review" after a ledger refusal
    failure_reason: PaymentFailureReason  # B-91: show this, not ``error``
    metadata: WebhookMetadata


class PaymentRailFailedPayload(_PaymentRailFailedPayloadRequired, total=False):
    """Delivered body for :attr:`WebhookEvent.PAYMENT_FAILED` when StarMoney
    stopped the payment itself — at or before the rail call (bank refusal,
    insufficient funds, hold about to lapse). Nothing was executed.

    Compare :class:`PaymentBankStatusPayload`: a ``payment.failed`` reported
    later by BDK's status callback has that shape instead (tell them apart by
    ``"error" in body``).
    """

    client_reference: str  # ADR-004: only present when the caller supplied one
    deferred_transfer_id: str  # only on a deferred transfer's settle payment
    # B-91: BDK's own words, only when BDK wrote any (≤ 200 characters, French).
    # For support and logs; the customer message keys off ``failure_reason``.
    bank_message: str
    # The fee line (transfer routes, 0.3.0): present only when the send confirmed
    # a quote (POST /v1/payments with quote_id); absent on a legacy send. Same
    # keys and meaning as :class:`FeeLine`.
    quote_id: str
    settlement_rail: str
    fees_minor: dict[str, int]
    fee_total_minor: int
    total_debit_minor: int
    # Fee-from-StarMoney (0.3.63), additive: see :class:`FeeLine`.
    debits: list[Debit]
    # 0.3.84 (owner, 1 Dec 2026), additive: the sum of every ``debits[].total_minor``,
    # what leaves ALL the customer's accounts. Display it; never add the debits up.
    # 0.3.86: when ``fee_known`` is False, do NOT show it (nor a fee line): it is the
    # amount alone, and the bank took a fee that was never recorded. Show the amount.
    debits_total_minor: int
    fee_source: FeeSource
    # 0.3.86 (owner, 2 Dec 2026): False only when a linked account paid without a quote
    # (its bank fee was never recorded): show the amount, no fee line, no total.
    fee_known: bool
    fee_grid_version: int
    # 0.3.22 (fee grid v2): which pricing segment and which rail paid for the send.
    segment: FeeSegment
    funding_rail: FundingRail
    # Bank B-113 (0.3.52): the credited account is the payer's own (a top-up from
    # a linked account to the vIBAN, a send to their own linked account); False
    # for a send to anyone else. Added at fan-out to every payment.* event, like
    # the fee line; read with ``.get(..., False)`` against an older bank.
    own_account_transfer: bool
    # #2591 (0.3.88): how the sender named the recipient, from the send's quote:
    # "iban" | "msisdn" (a phone number) | "beneficiary" (a saved payee); None
    # on a send confirmed without a quote. Added at fan-out like the fee line;
    # read with ``.get("beneficiary_type")`` against an older bank.
    beneficiary_type: Optional[str]
    # 0.3.89 (owner, 15 Dec 2026): set by the bank at EVERY delivery attempt from the
    # transfer's / payment's live status. ``superseded`` true = the event announces a
    # state already left behind (only deferred_transfer.sent, payment.initiated,
    # payment.accepted can be): answer 200, do not notify the customer. Read with
    # ``.get("superseded", False)`` / ``.get("current_status")`` against an older bank.
    superseded: bool
    current_status: Optional[str]


class _PaymentBankStatusPayloadRequired(TypedDict):
    event_type: str  # "payment.accepted" | "payment.completed" | "payment.failed"
    timestamp: str
    correlation_id: str
    transaction_id: str
    client_transaction_id: str
    user_id: str
    created_by_service: str
    rail_transaction_id: str
    idempotency_key: str
    amount: str
    currency: str
    provider: str  # "bdk"
    webhook_raw_data: dict  # BDK's callback, as received
    processed_webhook_data: dict  # {external_reference, new_status, accounting_date, message, ...}
    sm_reference: str  # StarMoney's reference for the customer to quote (0.3.0) — read this one
    customer_reference: str  # the same value under its 0.2.2 name; deprecated, dropped in 0.4.0
    metadata: WebhookMetadata


class PaymentBankStatusPayload(_PaymentBankStatusPayloadRequired, total=False):
    """Delivered body for :attr:`WebhookEvent.PAYMENT_ACCEPTED` /
    :attr:`WebhookEvent.PAYMENT_COMPLETED` / :attr:`WebhookEvent.PAYMENT_FAILED`
    when BDK's asynchronous status callback reports the outcome."""

    client_reference: str  # ADR-004: only present when the caller supplied one
    deferred_transfer_id: str  # only on a deferred transfer's settle payment
    # B-49: on payment.failed only — the bank had accepted, so always
    # "debited_under_review" on this path.
    funds: FundsOutcome
    # B-91: on payment.failed only — the closed reason, and BDK's own words when
    # its record carried any.
    failure_reason: PaymentFailureReason
    bank_message: str
    # Present (always "pending") only when the fee of a quoted vIBAN send is
    # being refunded after the bank's refusal; payment.fee_refunded follows.
    fee_refund: FeeRefundMarker
    # Beside fee_refund only: the fee being refunded, whole XOF (the sum of
    # the debit's fee lines; equals fee_total_minor on payment.fee_refunded).
    fee_refund_minor: int
    # The fee line (transfer routes, 0.3.0): present only when the send confirmed
    # a quote (POST /v1/payments with quote_id); absent on a legacy send. Same
    # keys and meaning as :class:`FeeLine`.
    quote_id: str
    settlement_rail: str
    fees_minor: dict[str, int]
    fee_total_minor: int
    total_debit_minor: int
    # Fee-from-StarMoney (0.3.63), additive: see :class:`FeeLine`.
    debits: list[Debit]
    # 0.3.84 (owner, 1 Dec 2026), additive: the sum of every ``debits[].total_minor``,
    # what leaves ALL the customer's accounts. Display it; never add the debits up.
    # 0.3.86: when ``fee_known`` is False, do NOT show it (nor a fee line): it is the
    # amount alone, and the bank took a fee that was never recorded. Show the amount.
    debits_total_minor: int
    fee_source: FeeSource
    # 0.3.86 (owner, 2 Dec 2026): False only when a linked account paid without a quote
    # (its bank fee was never recorded): show the amount, no fee line, no total.
    fee_known: bool
    fee_grid_version: int
    # 0.3.22 (fee grid v2): which pricing segment and which rail paid for the send.
    segment: FeeSegment
    funding_rail: FundingRail
    # Bank B-113 (0.3.52): the credited account is the payer's own (a top-up from
    # a linked account to the vIBAN, a send to their own linked account); False
    # for a send to anyone else. Added at fan-out to every payment.* event, like
    # the fee line; read with ``.get(..., False)`` against an older bank.
    own_account_transfer: bool
    # #2591 (0.3.88): how the sender named the recipient, from the send's quote:
    # "iban" | "msisdn" (a phone number) | "beneficiary" (a saved payee); None
    # on a send confirmed without a quote. Added at fan-out like the fee line;
    # read with ``.get("beneficiary_type")`` against an older bank.
    beneficiary_type: Optional[str]
    # 0.3.89 (owner, 15 Dec 2026): set by the bank at EVERY delivery attempt from the
    # transfer's / payment's live status. ``superseded`` true = the event announces a
    # state already left behind (only deferred_transfer.sent, payment.initiated,
    # payment.accepted can be): answer 200, do not notify the customer. Read with
    # ``.get("superseded", False)`` / ``.get("current_status")`` against an older bank.
    superseded: bool
    current_status: Optional[str]


class _PaymentFeeRefundedPayloadRequired(TypedDict):
    event_type: str  # always "payment.fee_refunded"
    timestamp: str
    correlation_id: str
    transaction_id: str
    client_transaction_id: str
    sm_reference: str  # the payment's reference for the customer to quote
    customer_reference: str  # the same value under its 0.2.2 name; deprecated, dropped in 0.4.0
    user_id: str  # the sender
    created_by_service: str
    fee_lines: list[FeeRefundLine]  # exactly the fee lines the debit carried
    fee_total_minor: int  # the sum of fee_lines: what went back to the sender
    refunded_at: str  # ISO-8601 UTC
    metadata: WebhookMetadata


class PaymentFeeRefundedPayload(_PaymentFeeRefundedPayloadRequired, total=False):
    """Delivered body for :attr:`WebhookEvent.PAYMENT_FEE_REFUNDED`.

    The fee of a quoted vIBAN send came back: BDK accepted the send, then
    refused it, and the ledger posted the refund. Follows a ``payment.failed``
    with ``funds="debited_under_review"`` and ``fee_refund="pending"``. The
    principal is NOT part of this event: it stays under review. Delivered to the
    sending service (USER_PRIVATE, owner-routed). No balance field.
    """

    client_reference: str  # ADR-004: only present when the caller supplied one
    deferred_transfer_id: str  # only on a deferred transfer's settle payment
    # 0.3.89 (owner, 15 Dec 2026): set by the bank at EVERY delivery attempt from the
    # transfer's / payment's live status. ``superseded`` true = the event announces a
    # state already left behind (only deferred_transfer.sent, payment.initiated,
    # payment.accepted can be): answer 200, do not notify the customer. Read with
    # ``.get("superseded", False)`` / ``.get("current_status")`` against an older bank.
    superseded: bool
    current_status: Optional[str]


class _PaymentReversedPayloadRequired(TypedDict):
    event_type: str  # always "payment.reversed"
    timestamp: str
    correlation_id: str
    transaction_id: str
    client_transaction_id: str
    sm_reference: str  # the payment's reference for the customer to quote
    customer_reference: str  # the same value under its 0.2.2 name; deprecated, dropped in 0.4.0
    user_id: str  # the sender
    created_by_service: str
    currency: str  # e.g. "XOF"
    prior_status: str  # always "failed" today
    reason: str  # always "rail_rejected_after_acceptance" today
    amount_minor: int  # the principal returned to the sender, whole XOF
    fee_returned_minor: int  # the fee THIS event brings back; 0 if payment.fee_refunded did
    fee_refunded_earlier: bool  # True when payment.fee_refunded already returned the fee
    returned_at: str  # ISO-8601 UTC
    metadata: WebhookMetadata


class PaymentReversedPayload(_PaymentReversedPayloadRequired, total=False):
    """Delivered body for :attr:`WebhookEvent.PAYMENT_REVERSED`.

    Awa's 50 000 F RTGS send was accepted by the bank (her account was debited
    52 500 F with the 2 500 F fee), then refused: ``payment.failed`` with
    ``funds="debited_under_review"``, then ``payment.fee_refunded``. Two days
    later the bank returns the 50 000 F and the ledger books it: this event, with
    ``amount_minor=50000``, ``fee_returned_minor=0``, ``fee_refunded_earlier=True``.
    Delivered to the sending service (USER_PRIVATE, owner-routed). No balance
    field, no operator name, no bank reference.
    """

    client_reference: str  # ADR-004: only present when the caller supplied one
    deferred_transfer_id: str  # only on a deferred transfer's settle payment
    # Bank B-113 (0.3.52): the credited account is the payer's own (a top-up from
    # a linked account to the vIBAN, a send to their own linked account); False
    # for a send to anyone else. Added at fan-out to every payment.* event, like
    # the fee line; read with ``.get(..., False)`` against an older bank.
    own_account_transfer: bool
    # #2591 (0.3.88): how the sender named the recipient, from the send's quote:
    # "iban" | "msisdn" (a phone number) | "beneficiary" (a saved payee); None
    # on a send confirmed without a quote. Added at fan-out like the fee line;
    # read with ``.get("beneficiary_type")`` against an older bank.
    beneficiary_type: Optional[str]
    # 0.3.89 (owner, 15 Dec 2026): set by the bank at EVERY delivery attempt from the
    # transfer's / payment's live status. ``superseded`` true = the event announces a
    # state already left behind (only deferred_transfer.sent, payment.initiated,
    # payment.accepted can be): answer 200, do not notify the customer. Read with
    # ``.get("superseded", False)`` / ``.get("current_status")`` against an older bank.
    superseded: bool
    current_status: Optional[str]


class _AccountLifecyclePayloadRequired(TypedDict):
    event_type: str  # account.opened | account.kyc.verified | account.kyc.review_required
    timestamp: str
    correlation_id: str
    user_id: str  # the account holder
    created_by_service: str
    account_reference: str  # the holder's vIBAN
    account_state: str  # active_pre_kyc (opened / review_required) or verified
    metadata: WebhookMetadata


class AccountLifecyclePayload(_AccountLifecyclePayloadRequired, total=False):
    """Delivered body for the account-lifecycle events (ADR-002):
    :attr:`WebhookEvent.ACCOUNT_OPENED`, :attr:`WebhookEvent.ACCOUNT_KYC_VERIFIED`
    and :attr:`WebhookEvent.ACCOUNT_KYC_REVIEW_REQUIRED` share one shape.

    Delivered to the account's owning service (USER_PRIVATE). PII-free: no
    name, document or rejection reason.
    """

    client_reference: str  # ADR-004: only present when the caller supplied one


AccountOpenedPayload = AccountLifecyclePayload


class _ProfileUpdatedRequired(TypedDict):
    event_type: str  # profile.updated | profile.email_changed
    timestamp: str
    correlation_id: str
    user_id: str
    created_by_service: str
    profile_change_id: str  # pc_<26 hex>
    changed_fields: list[str]  # email | phone_number | first_name | last_name | ...
    changed_at: str  # RFC 3339 Z
    sm_reference: str
    customer_reference: str  # deprecated name of sm_reference
    metadata: WebhookMetadata


class ProfileUpdatedPayload(_ProfileUpdatedRequired, total=False):
    """Delivered body for :attr:`WebhookEvent.PROFILE_UPDATED` and
    :attr:`WebhookEvent.PROFILE_EMAIL_CHANGED` (service 0.3.96). USER_PRIVATE,
    owner-routed to the service that made the change. Field names only; the
    e-mail pair is MASKED and present on ``profile.email_changed`` only."""

    email_masked: str  # s***@gmail.com
    previous_email_masked: str


class _BeneficiaryAddedRequired(TypedDict):
    event_type: str  # beneficiary.added
    timestamp: str
    correlation_id: str
    user_id: str  # the saver
    created_by_service: str
    beneficiary_id: str
    beneficiary_request_id: str
    name: str  # the saver's own label
    phone_number: str  # E.164 (normalised)
    iban: str  # the holder's new vIBAN
    kind: str  # "starmoney"
    activated_at: str
    metadata: WebhookMetadata


class BeneficiaryAddedPayload(_BeneficiaryAddedRequired, total=False):
    """Delivered body for :attr:`WebhookEvent.BENEFICIARY_ADDED` (B-27 contract
    §4): a pending request became a beneficiary. USER_PRIVATE, routed to the
    saver's service. ``client_reference`` only when the saver supplied one."""

    client_reference: str


class _BeneficiaryRequestExpiredRequired(TypedDict):
    event_type: str  # beneficiary_request.expired
    timestamp: str
    correlation_id: str
    user_id: str  # the saver
    created_by_service: str
    beneficiary_request_id: str
    name: str
    phone_number: str
    saved_at: str
    expired_at: str
    reason: str  # "no_account"
    metadata: WebhookMetadata


class BeneficiaryRequestExpiredPayload(_BeneficiaryRequestExpiredRequired, total=False):
    """Delivered body for :attr:`WebhookEvent.BENEFICIARY_REQUEST_EXPIRED`
    (B-27 contract §4). USER_PRIVATE, routed to the saver's service."""

    client_reference: str


AccountKycVerifiedPayload = AccountLifecyclePayload
AccountKycReviewRequiredPayload = AccountLifecyclePayload


__all__ = [
    "WebhookMetadata",
    "FeeLine",
    "Debit",
    "DebitLine",
    "DebitLineKind",
    "DebitAccount",
    "FeeSource",
    "FundsOutcome",
    "PaymentFailureReason",
    "FeeRefundMarker",
    "FeeRefundLine",
    "BeneficiaryAddedPayload",
    "BeneficiaryRequestExpiredPayload",
    "DeferredTransferSentPayload",
    "DeferredTransferSettledPayload",
    "DeferredTransferClosedPayload",
    "DeferredTransferExpiredPayload",
    "DeferredTransferCancelledPayload",
    "PaymentInitiatedPayload",
    "PaymentRailFailedPayload",
    "PaymentBankStatusPayload",
    "PaymentFeeRefundedPayload",
    "PaymentReceivedPayload",
    "AccountLifecyclePayload",
    "AccountOpenedPayload",
    "AccountKycVerifiedPayload",
    "AccountKycReviewRequiredPayload",
]
