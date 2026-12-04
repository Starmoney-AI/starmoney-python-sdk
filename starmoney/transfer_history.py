"""Typed shape of ``GET /v1/accounts/transfers`` (``accounts.get_transfer_history``).

One newest-first list of BOTH directions for a holder. ``direction`` is
``"out"`` (a send StarMoney orchestrated) or ``"in"`` (an inbound credit on the
holder's vIBAN, read live from the vIBAN ledger; nothing about it is stored by
StarMoney). These are structural types for editor/type-checker help; the SDK
returns the parsed JSON dict unchanged.
"""

from __future__ import annotations

from typing import Literal, Optional, TypedDict

from .webhooks.payloads import Debit, FeeSource

TransferDirection = Literal["in", "out"]


class _TransferHistoryRowBase(TypedDict):
    """Keys present on EVERY row, whichever the direction."""

    id: str  # out: the transaction row id; in: the ledger entry id (always present)
    direction: TransferDirection
    amount_minor: int  # whole XOF
    currency: str
    # in: always "completed". out: pending | processing | accepted | completed |
    # failed | cancelled.
    status: str
    date: str  # ISO 8601, UTC
    # The holder's own vIBAN, unmasked. None on an out row sent from a linked
    # (non-vIBAN) account.
    account_reference: Optional[str]
    account_label: Optional[str]  # "Compte StarMoney" when account_reference is set
    # in: who paid, when known (an in-network sender's first name; None for an
    # external credit). out: the recipient's name.
    counterparty_name: Optional[str]
    # in: the in-network sender's vIBAN (None for an external credit or a sender
    # paying from a linked BDK account). out: the recipient IBAN.
    counterparty_iban: Optional[str]
    motif: Optional[str]  # in: the inbound libelle. out: the description
    # The reference both parties quote ('SM-7KQ4X-9TDB2'). On an in row: the
    # sender's, when the libelle carries it; None on a credit that predates it.
    sm_reference: Optional[str]
    customer_reference: Optional[str]  # same value as sm_reference, until 0.4.0
    # out: the phone transfer this payment settles (bank B-15), else None; lets a
    # caller that also lists deferred transfers show the pair once. in: None.
    deferred_transfer_id: Optional[str]


class TransferHistoryRow(_TransferHistoryRowBase, total=False):
    """A row of the merged list. The keys below are what an ``out`` row has always
    carried, unchanged; they are present but null on an ``in`` row (a credit has no
    transaction of ours)."""

    transaction_id: str
    client_transaction_id: Optional[str]
    from_user_id: str
    recipient_iban: str
    recipient_name: str
    amount: str
    transaction_type: str
    rail_name: str
    description: str
    created_at: str
    # Fee line of a quote-confirmed send; every key None on a legacy send.
    quote_id: Optional[str]
    settlement_rail: Optional[str]
    fees_minor: Optional[dict[str, int]]
    fee_total_minor: Optional[int]
    total_debit_minor: Optional[int]
    fee_grid_version: Optional[int]
    # 0.3.22 (fee grid v2): the pricing segment and the rail that paid; None on a
    # send that confirmed no quote. ``total_debit_minor`` is what left the paying account.
    segment: Optional[Literal["p2p", "b2c", "b2b", "marketplace"]]
    funding_rail: Optional[Literal["viban", "bdk"]]
    # Fee-from-StarMoney (0.3.63), additive: the per-account breakdown (``debits[]``,
    # one row per payment: the fee is a line on it, never a row of its own) and
    # where StarMoney's fee comes from; absent from a bank older than 0.3.63.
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
    # B-78 (absent from a bank older than this field). out: the sender's saved
    # payee for this send and the name it carries NOW (the name at send time if
    # the payee was deleted); None when the send matched no saved payee. in (B-79):
    # the holder's own active payee whose IBAN is the payer's, its current name;
    # None when the payer's IBAN is unknown or matches no (or two) payees.
    # ``counterparty_name`` stays the verified holder name.
    payee_id: Optional[str]
    payee_name: Optional[str]
    # Bank B-113 (0.3.52): the money moved between two of the holder's own
    # accounts. out: the send credited their own vIBAN or linked account (a
    # top-up); in: the credit of such a send. False otherwise and on rows from
    # before 0.3.52; absent from an older bank.
    own_account_transfer: bool
    # #2591 (0.3.88), out rows: how the sender named the recipient, from the
    # send's quote: "iban" | "msisdn" (a phone number) | "beneficiary" (a saved
    # payee). None on a send confirmed without a quote, and on in rows. A phone
    # send that settled at once into a customer's vIBAN says "msisdn" but has no
    # deferred_transfer_id. Absent from an older bank.
    beneficiary_type: Optional[str]


class TransferHistoryPage(TypedDict):
    user_id: str
    transfers: list[TransferHistoryRow]
    limit: int
    # Legacy paging. Skips this many rows of the MERGED list; ignored when a
    # cursor is passed. Page with ``next_cursor`` instead.
    offset: int
    # Pass back as ``cursor=`` for the next page; None at the end of the list.
    next_cursor: Optional[str]
