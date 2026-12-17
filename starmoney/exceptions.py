"""StarMoney Python SDK - Custom Exceptions"""

from typing import Any, Optional


def _default_kind_for_status(status_code: int) -> str:
    """Best-effort ``kind`` when the server's response doesn't carry one
    (legacy body, or a status this SDK doesn't recognise) — see B-32."""
    if status_code in (400, 422):
        return "validation"
    if status_code in (403, 404, 409, 429):
        return "state"
    if status_code >= 500:
        return "technical"
    return "validation"


def _parse_envelope(response_data: Optional[dict[str, Any]], status_code: int) -> dict[str, Any]:
    """Parse the B-32 error envelope into
    ``{error_code, kind, errors, error_id, message}``.

    Top-level keys are read first; a ``detail`` dict (either the current
    release's one-release legacy-compat object, or an old server's nested
    shape) is the fallback for every field — so this parses the flat shape,
    the transitional flat+``detail``-object shape, and the pre-B-32 nested
    shape with the same code. ``errors`` is always a list (never ``None``).
    """
    data = response_data or {}
    nested = data.get("detail") if isinstance(data.get("detail"), dict) else {}

    error_code = data.get("error_code") or nested.get("error_code") or ""
    kind = data.get("kind") or nested.get("kind") or _default_kind_for_status(status_code)
    errors = data.get("errors")
    if errors is None:
        errors = nested.get("errors")
    if not isinstance(errors, list):
        errors = []
    error_id = data.get("error_id") or nested.get("error_id")
    message = data.get("message") or nested.get("message")

    return {
        "error_code": error_code,
        "kind": kind,
        "errors": errors,
        "error_id": error_id,
        "message": message,
    }


class StarmoneyError(Exception):
    """Base exception for all StarMoney SDK errors."""

    pass


class APIError(StarmoneyError):
    """
    Error from StarMoney API response.

    Attributes:
        status_code: HTTP status code
        message: Developer-facing English — the envelope's top-level
            ``message`` when present, else its (deprecated, one-release)
            ``detail.message``, else the ``message`` the caller/http_client
            passed in (e.g. derived from response text on a transport error).
        response_data: Full response data from API
        error_code: Machine-readable code from the B-32 envelope ("" when
            the server didn't send one — e.g. a transport-level failure).
        kind: One of "validation" | "state" | "technical" (B-32). Parsed from
            the envelope when present, else a best-effort default by status.
        errors: Field-level detail list from the envelope. Never ``None`` —
            ``[]`` when there is none.
        error_id: The server's correlation id for this error, when present.
    """

    def __init__(
        self, status_code: int, message: str, response_data: Optional[dict[str, Any]] = None
    ):
        self.status_code = status_code
        self.response_data = response_data or {}
        envelope = _parse_envelope(self.response_data, status_code)
        self.message: str = envelope["message"] or message
        self.error_code: str = envelope["error_code"]
        self.kind: str = envelope["kind"]
        self.errors: list[dict[str, Any]] = envelope["errors"]
        self.error_id: Optional[str] = envelope["error_id"]
        super().__init__(f"[{status_code}] {self.message}")


class AuthenticationError(APIError):
    """401 - Invalid or expired authentication credentials."""

    pass


class ValidationError(APIError):
    """400 - Invalid request data or parameters."""

    pass


class PaymentNotFoundError(APIError):
    """404 - Payment not found."""

    pass


class DuplicateResourceError(APIError):
    """409 - Resource already exists (e.g., duplicate payment or beneficiary).

    For beneficiaries the server returns ``error_code == "DUPLICATE_BENEFICIARY"``
    alongside the 409.
    """

    @property
    def existing_id(self) -> Optional[str]:
        """Id of the row that already exists, when the server names it:
        ``beneficiary_id`` (an active beneficiary with that IBAN) or
        ``beneficiary_request_id`` (a pending request for that number)."""
        d = self.response_data or {}
        legacy = d.get("detail") if isinstance(d.get("detail"), dict) else {}
        detail = {**legacy, **{k: v for k, v in d.items() if k != "detail"}}
        if not isinstance(detail, dict):
            return None
        return detail.get("beneficiary_id") or detail.get("beneficiary_request_id")

    pass


class InvalidIBANError(APIError):
    """422 - IBAN failed validation (bad format/length or mod-97 checksum).

    Raised both client-side (fast-fail before the request, from
    ``beneficiaries.create``/``update``) and when the server responds with
    ``error_code == "INVALID_IBAN"``. Distinguishable from
    ``DuplicateResourceError`` (duplicate), ``AuthenticationError``
    (unauthorized), and a generic ``APIError``, so a caller can tell the user
    to correct the IBAN before anything is persisted.
    """

    def __init__(
        self,
        message: str = "Invalid IBAN",
        response_data: Optional[dict[str, Any]] = None,
        status_code: int = 422,
    ):
        super().__init__(status_code, message, response_data)


class PreKycCeilingExceededError(APIError):
    """403 - the send exceeds the PER-SEND ceiling of a holder the bank has not
    verified yet (``error_code == "PRE_KYC_CEILING_EXCEEDED"``)."""

    pass


class QuoteBreakdownMissingError(StarmoneyError):
    """A quote came back without its full breakdown and total (0.3.85).

    Owner, 2 Dec 2026: «if the bank sends us a quote, it must have a breakdown AND a
    total. All the time.» ``payments.quote`` raises this instead of returning a quote
    that lacks ``debits`` (at least one entry, each with its ``lines``),
    ``debits_total_minor`` or ``fee_source``, or whose total is not the sum of its
    debits. The same check runs on the ``deferred_quote`` of a
    ``RECIPIENT_HAS_NO_ACCOUNT`` refusal. Never show the customer a price from such a
    quote: it is a bank defect, report it with ``problems``.
    """

    def __init__(self, where: str, problems: list[str]):
        self.where = where
        self.problems = problems
        super().__init__(f"{where} has no complete breakdown: {'; '.join(problems)}")


class RecipientLimitReachedError(APIError):
    """403 - the RECIPIENT has reached the limit of what an unverified account may
    hold (``error_code == "RECIPIENT_LIMIT_REACHED"``, B-102).

    The send would push the payee's balance past the pre-KYC balance cap, so the
    bank refused it before anything was held or parked. For a payee who has an
    account the payload carries NO figure (their balance and headroom are theirs);
    the fixed message is the whole answer. Lifted when the payee is verified.
    Raised by ``payments.quote``, ``payments.send`` and ``deferred_transfers.send``.

    B-118: when the number has no account yet, ``recipient_status`` is
    ``"no_account"`` and ``ceiling_minor`` is the published cap, so the caller can
    say «a new customer cannot receive more than 200 000 F until they open and
    verify their account». Both are ``None`` otherwise.
    """

    @property
    def recipient_status(self) -> Optional[str]:
        return self.response_data.get("recipient_status")

    @property
    def ceiling_minor(self) -> Optional[int]:
        return self.response_data.get("ceiling_minor")


class PreKycTotalCeilingExceededError(APIError):
    """403 - the send would take the holder's CUMULATIVE sends past the pre-KYC
    total ceiling (``error_code == "PRE_KYC_TOTAL_CEILING_EXCEEDED"``).

    Lifetime until the bank verifies the holder — there is no reset date.
    ``remaining_minor`` is what may still be sent (« envois possibles »): a
    count of the holder's own sends, NOT the money in their account.
    """

    @property
    def ceiling_minor(self) -> Optional[int]:
        return self.response_data.get("ceiling_minor")

    @property
    def consumed_minor(self) -> Optional[int]:
        return self.response_data.get("consumed_minor")

    @property
    def pending_minor(self) -> Optional[int]:
        return self.response_data.get("pending_minor")

    @property
    def remaining_minor(self) -> Optional[int]:
        return self.response_data.get("remaining_minor")


class PreKycMonthlyCeilingExceededError(PreKycTotalCeilingExceededError):
    """403 - the send would take the holder's sends of the current UTC calendar
    month past the pre-KYC monthly ceiling
    (``error_code == "PRE_KYC_MONTHLY_CEILING_EXCEEDED"``, service 0.3.53, B-114).

    A subclass of ``PreKycTotalCeilingExceededError``: a handler written for the
    lifetime refusal still catches it, with the same figures. ``resets_on`` is
    the first day of next month (UTC, ISO date) when the count starts again.
    Example: Moussa (unverified) sent 150 000 F on 3 Nov; on 20 Nov a 60 000 F
    send is refused with ``remaining_minor`` 50 000 and ``resets_on``
    ``"2026-12-01"``. Lifted when the bank verifies the holder.
    """

    @property
    def resets_on(self) -> Optional[str]:
        return self.response_data.get("resets_on")


class SelfTransferNotAllowedError(APIError):
    """422 ``SELF_TRANSFER_NOT_ALLOWED`` — the number, handle or vIBAN is the
    caller's own (B-27 contract §1/§5). Raised by ``beneficiaries.create``,
    ``payments.*`` and ``deferred_transfers.send``. Exception on the server:
    the customer's own linked bank account, by IBAN."""


class ProfileConsentRequiredError(APIError):
    """422 ``PROFILE_CONSENT_REQUIRED`` (service 0.3.96, owner 17 Dec 2026): a
    profile change (email, phone, name, document or address) reached the bank
    without ``consent_evidence``. Nothing was written. Ask the customer their
    code and resend with the fresh ``chat_session_pin_v1`` evidence. A stale,
    reused or malformed one is ``UP3_EXPIRED`` (410) / ``UP3_EVIDENCE_REUSED``
    (409) / ``UP3_SCHEMA_INVALID`` / ``UP3_TYPE_NOT_ACCEPTED`` (422) on
    ``error_code``."""


class InvalidPhoneError(APIError):
    """422 ``INVALID_PHONE`` — the phone number failed normalisation
    (libphonenumber). ``response_data["detail"]["errors"]`` names the field."""


class PhoneCountryNotSupportedError(InvalidPhoneError):
    """422 ``PHONE_COUNTRY_NOT_SUPPORTED`` — the recipient number is valid but
    its country is outside this environment's allow-list (B-45; off on stage).
    ``errors[0].expected`` lists the allowed ISO codes, e.g. ``"SN"``.
    Subclasses InvalidPhoneError, so an existing ``except InvalidPhoneError``
    still catches it."""


class BeneficiaryAddLimitReachedError(APIError):
    """429 ``BENEFICIARY_ADD_LIMIT_REACHED`` — more than 20 phone/handle adds
    in the rolling 24 h (201 and 202 both count). ``retry_after_seconds`` says
    when the oldest add leaves the window."""

    @property
    def retry_after_seconds(self) -> Optional[int]:
        d = self.response_data or {}
        legacy = d.get("detail") if isinstance(d.get("detail"), dict) else {}
        detail = {**legacy, **{k: v for k, v in d.items() if k != "detail"}}
        if not isinstance(detail, dict):
            return None
        value = detail.get("retry_after_seconds")
        return int(value) if value is not None else None


class RateLimitError(APIError):
    """429 - Too many requests."""

    pass


class ServerError(APIError):
    """500+ - Internal server error."""

    pass


class NoVibanAccountError(APIError):
    """404 - the holder has no vIBAN (yet), so there is no balance to read
    (``error_code == "NO_VIBAN_ACCOUNT"``)."""

    pass


class AccountNotPayableError(APIError):
    """409 - the holder's vIBAN account is closed (``error_code == "ACCOUNT_NOT_PAYABLE"``)."""

    pass


class LedgerUnavailableError(ServerError):
    """503 - the vIBAN ledger could not be read (``error_code == "LEDGER_UNAVAILABLE"``).
    Transient: retry later."""

    pass


class LinkedAccountReferenceMissingError(APIError):
    """409 - the linked BDK account's IBAN was never given, so its balance cannot be
    read (``error_code == "LINKED_ACCOUNT_REFERENCE_MISSING"``). Ask the holder once
    and save it with ``accounts.set_rail_account_reference``, then read again. B-92."""

    pass


class LinkedAccountRejectedError(APIError):
    """409 - BDK refused the saved IBAN for the holder's contract
    (``error_code == "LINKED_ACCOUNT_REJECTED"``): it is not the account those
    credentials open. The holder corrects it. B-92."""

    pass


class BankUnavailableError(ServerError):
    """503 - BDK could not be read (``error_code == "BANK_UNAVAILABLE"``).
    Transient: retry later. B-92."""

    pass


class LinkableAccountNotFoundError(APIError):
    """404 - no registered account lets this holder link this IBAN
    (``error_code == "LINKABLE_ACCOUNT_NOT_FOUND"``). One answer for «not
    registered» and «registered to another phone number». The holder checks
    the IBAN; nothing was stored. B-95."""

    pass


class LinkVerificationFailedError(APIError):
    """409 - the registered account did not verify at BDK
    (``error_code == "LINK_VERIFICATION_FAILED"``). A bank-side data problem:
    tell the holder to try later; nothing was stored. B-95."""

    pass


class InstitutionAlreadyLinkedError(APIError):
    """409 - the holder already linked an account at this institution and asked to
    link a different IBAN there (``error_code == "INSTITUTION_ALREADY_LINKED"``,
    B-101). One account per institution; the stored IBAN is unchanged. Tell the
    holder which account is linked (``linked_account_reference_masked``, last 4
    only); to change it, ``unlink_rail`` then ``link_rail``. Linking the SAME IBAN
    again is not an error (200 ``already_linked``).

    RETIRED in service 0.3.51 (B-112): a different IBAN at the same bank is now a
    new link, so the service no longer raises this. Kept so existing ``except``
    clauses still import."""

    @property
    def institution_code(self) -> Optional[str]:
        return self.response_data.get("institution_code")

    @property
    def linked_account_reference_masked(self) -> Optional[str]:
        return self.response_data.get("linked_account_reference_masked")


class LinkLimitReachedError(APIError):
    """409 - the holder already has the maximum number of linked accounts
    (``error_code == "LINK_LIMIT_REACHED"``, B-112, service 0.3.51; 5, all banks
    together). Nothing was linked. ``limit`` is the cap; unlink one to link another."""

    @property
    def limit(self) -> Optional[int]:
        return self.response_data.get("limit")


class LinkNotFoundError(APIError):
    """404 - the ``link_id`` names none of the holder's active linked accounts
    (``error_code == "LINK_NOT_FOUND"``, B-112, service 0.3.51): unknown, unlinked,
    or another holder's (one answer for all three). On a quote, the picked account
    is never swapped for another; on a confirm, preview again."""

    @property
    def link_id(self) -> Optional[str]:
        return self.response_data.get("link_id")


class LinkIdRequiredError(APIError):
    """409 - a per-rail call (``unlink_rail``, ``set_rail_account_reference``) is
    ambiguous because the holder linked several accounts on that rail
    (``error_code == "LINK_ID_REQUIRED"``, B-112, service 0.3.51). Nothing changed;
    use the per-link call (``unlink_link``) with a ``link_id`` from ``links()``."""

    @property
    def rail_name(self) -> Optional[str]:
        return self.response_data.get("rail_name")


class LinkInUseError(APIError):
    """409 - the account cannot be unlinked yet: a deferred transfer it pays is
    already being claimed (claimed, parked for the recipient's verification, or
    settling) (``error_code == "LINK_IN_USE"``, W-310, service 0.3.57). Nothing was
    unlinked or cancelled. ``deferred_transfer_ids`` lists them; unlink once they
    have settled. Example: Awa sent 5 000 F from «Épargne» to Sandrine, who is
    claiming it; ``unlink_link(awa, epargne)`` → this error with that transfer's id."""

    @property
    def link_id(self) -> Optional[str]:
        return self.response_data.get("link_id")

    @property
    def deferred_transfer_ids(self) -> list[str]:
        return list(self.response_data.get("deferred_transfer_ids") or [])


class LinkedFundingNotAllowedError(APIError):
    """409 - a deferred transfer (a phone with no open StarMoney account) cannot be
    paid from a linked account (``error_code == "LINKED_FUNDING_NOT_ALLOWED"``, owner
    ruling 25 Nov 2026, service 0.3.74). Raised by the quote (``recipient_status`` set)
    and by ``deferred_transfers.send`` for a pull or a quote priced for a linked
    account. Nothing was stored or held. Offer the StarMoney account
    (``allowed_funding_rails`` = ``["viban"]``) or an invitation instead. Example: Awa
    picks «Épargne» to send 25 000 F to +221 77 000 00 01, who has no account."""

    @property
    def allowed_funding_rails(self) -> list[str]:
        return list(self.response_data.get("allowed_funding_rails") or [])

    @property
    def recipient_status(self) -> Optional[str]:
        return self.response_data.get("recipient_status")


class FundingRailChangedError(APIError):
    """409 - between the preview and the confirm the rail that funds the send changed
    (``error_code == "FUNDING_RAIL_CHANGED"``, 0.3.22). The quote priced a send funded
    from the sender's vIBAN (``viban``) or from their linked BDK account (``bdk``) and
    the confirm would now fund it from the other, so the quoted fee is not the fee
    this send would bear. Nothing was written and the quote is not spent: preview
    again, show the new fee, confirm the new quote. A quote is never repriced silently."""

    @property
    def quoted_funding_rail(self) -> Optional[str]:
        return self.response_data.get("quoted_funding_rail")

    @property
    def current_funding_rail(self) -> Optional[str]:
        return self.response_data.get("current_funding_rail")


class FeeFundsInsufficientError(APIError):
    """402 - the send is paid from a linked account, StarMoney's fee is taken from
    the customer's StarMoney vIBAN, and that vIBAN cannot cover it
    (``error_code == "FEE_FUNDS_INSUFFICIENT"``, 0.3.63). Raised by the quote and by
    the confirm; nothing moved. The customer tops up the StarMoney account (or the
    send is refused), then asks again. Distinct from ``INSUFFICIENT_FUNDS``, which
    is the paying account itself."""

    @property
    def starmoney_fee_minor(self) -> Optional[int]:
        return self.response_data.get("starmoney_fee_minor")

    @property
    def available_minor(self) -> Optional[int]:
        return self.response_data.get("available_minor")

    @property
    def shortfall_minor(self) -> Optional[int]:
        return self.response_data.get("shortfall_minor")


class InvalidSignatureError(StarmoneyError):
    """Webhook signature validation failed."""

    pass


# ---------------------------------------------------------------------------
# UP3 protocol errors — 13 stable codes from SPEC.md §6.1
# These are raised by the SDK's UP3 resource and by the HTTP client when the
# API response body contains a UP3_* error code.
#
# HTTP -> UP3 code mapping (per docs/up3-chatbot-integration.md §5.3):
#   400 -> UP3_SCHEMA_INVALID
#   401 -> UP3_SIG_INVALID, UP3_KEY_NOT_REGISTERED
#   409 -> UP3_REPLAY
#   410 -> UP3_EXPIRED
#   422 -> all other UP3 codes
# ---------------------------------------------------------------------------


class UP3Error(StarmoneyError):
    """Base class for all UP3 protocol errors surfaced by the SDK.

    Carries the same B-32 attributes as ``APIError`` (``error_code``,
    ``kind``, ``errors``, ``error_id``) so callers can branch on them
    uniformly regardless of whether the server refused with a UP3_* code or
    any other domain error. ``error_code`` defaults to ``self.code`` (the
    UP3-specific identifier, e.g. ``"UP3_SIG_INVALID"``) when the response
    doesn't carry its own — which is the common case, since the server's
    UP3Error.error_code IS ``exc.code``.
    """

    code: str = "UP3_UNKNOWN"

    def __init__(self, message: str = "", response_data: Optional[dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.response_data = response_data or {}
        envelope = _parse_envelope(self.response_data, 422)
        self.message: str = envelope["message"] or message
        self.error_code: str = envelope["error_code"] or self.code
        self.kind: str = envelope["kind"]
        self.errors: list[dict[str, Any]] = envelope["errors"]
        self.error_id: Optional[str] = envelope["error_id"]

    def __str__(self) -> str:
        return f"{self.code}: {self.message}" if self.message else self.code


class UP3SignatureInvalid(UP3Error):
    """UP3_SIG_INVALID — Mandate signature did not verify (HTTP 401)."""

    code = "UP3_SIG_INVALID"


class UP3KeyNotRegistered(UP3Error):
    """UP3_KEY_NOT_REGISTERED — Unknown issuer (HTTP 401)."""

    code = "UP3_KEY_NOT_REGISTERED"


class UP3ChainBroken(UP3Error):
    """UP3_CHAIN_BROKEN — Intent/Cart references inconsistent (HTTP 422)."""

    code = "UP3_CHAIN_BROKEN"


class UP3Expired(UP3Error):
    """UP3_EXPIRED — Mandate expired (HTTP 410)."""

    code = "UP3_EXPIRED"


class UP3Replay(UP3Error):
    """UP3_REPLAY — a cart id was reused with different content, or by a different
    user/service (HTTP 409).

    A same-seed retry with the same content is NOT an error: the API answers
    HTTP 200 with the original payment and its stored PaymentMandate at the
    latest revision (ADR-005).
    """

    code = "UP3_REPLAY"


class UP3AmountExceedsIntent(UP3Error):
    """UP3_AMOUNT_EXCEEDS_INTENT — cart.amount_minor > intent.max_amount_minor (HTTP 422)."""

    code = "UP3_AMOUNT_EXCEEDS_INTENT"


class UP3SchemaInvalid(UP3Error):
    """UP3_SCHEMA_INVALID — Envelope failed JSON schema (HTTP 400)."""

    code = "UP3_SCHEMA_INVALID"


class UP3TypeNotAccepted(UP3Error):
    """UP3_TYPE_NOT_ACCEPTED — the cart's ``user_consent_evidence.type`` is not a
    customer-present proof the bank accepts (HTTP 422). Since 0.3.44 (P19) the
    accepted set is one constant for every issuer — ``chat_session_pin_v1`` today;
    ``service_attestation`` (the service's own word) is refused. ``errors[0]`` is
    ``{field: "payload.user_consent_evidence.type", rule: "enum.invalid",
    expected: "chat_session_pin_v1"}``. A refusal, nothing written: ask the user
    their code and mint a new cart with the fresh check.
    """

    code = "UP3_TYPE_NOT_ACCEPTED"


class UP3RevisionFieldDrift(UP3Error):
    """UP3_REVISION_FIELD_DRIFT — PaymentMandate revision changed immutable field (HTTP 422)."""

    code = "UP3_REVISION_FIELD_DRIFT"


class UP3StatusInvalid(UP3Error):
    """UP3_STATUS_INVALID — PaymentMandate status outside closed enum (HTTP 422)."""

    code = "UP3_STATUS_INVALID"


class UP3BeneficiaryDrift(UP3Error):
    """UP3_BENEFICIARY_DRIFT — payment.beneficiary_iban != cart.beneficiary_iban (HTTP 422)."""

    code = "UP3_BENEFICIARY_DRIFT"


class UP3RailDrift(UP3Error):
    """UP3_RAIL_DRIFT — payment.rail != cart.rail (HTTP 422)."""

    code = "UP3_RAIL_DRIFT"


class UP3RevisionRegression(UP3Error):
    """UP3_REVISION_REGRESSION — revision != prior+1 or prior was terminal (HTTP 422)."""

    code = "UP3_REVISION_REGRESSION"


class UP3MandateRequired(UP3Error):
    """UP3_MANDATE_REQUIRED — this send carried no Intent + Cart chain (HTTP 409).

    Since 0.3.44 (P19) every send on ``POST /v1/payments`` and
    ``POST /v1/deferred-transfers/send`` needs the chain, with a customer-present
    proof in the cart, for every service but the bank's own; there is no
    per-issuer switch. A refusal: nothing was sent, nothing held, nothing
    written. It is NOT a duplicate. Use ``send_with_mandates(...)``.
    """

    code = "UP3_MANDATE_REQUIRED"


class UP3PayerMismatch(UP3Error):
    """UP3_PAYER_MISMATCH — cart.user_ref does not resolve to the authenticated
    payer (HTTP 409). A refusal, nothing written. (Profile P2.)"""

    code = "UP3_PAYER_MISMATCH"


class UP3IssuerMismatch(UP3Error):
    """UP3_ISSUER_MISMATCH — cart.issuer is not the authenticated caller
    (HTTP 409). A refusal, nothing written. (Profile P3.)"""

    code = "UP3_ISSUER_MISMATCH"


class UP3TypeRequiredMissing(UP3Error):
    """UP3_TYPE_REQUIRED_MISSING — RETIRED in 0.3.44 (P19): the per-issuer
    required-type policy is gone; a cart whose type the bank does not accept is
    ``UP3_TYPE_NOT_ACCEPTED``. The code is kept reserved and is no longer
    raised by the bank; the class stays so older envelopes still map."""

    code = "UP3_TYPE_REQUIRED_MISSING"


class UP3ExecutionModeMismatch(UP3Error):
    """UP3_EXECUTION_MODE_MISMATCH — the cart's ``payload.execution_mode``
    contradicts the signed quote's outcome or the request's ``funding_source``
    (HTTP 409). A refusal, nothing written. ``errors[0]`` is
    ``{"field": "payload.execution_mode", "rule": "quote.outcome" | "quote.match",
    "expected": <the mode reality supports>}``. (B-40.)"""

    code = "UP3_EXECUTION_MODE_MISMATCH"


class UP3CartAbandoned(UP3Error):
    """UP3_CART_ABANDONED — this ``cart.id`` was abandoned with
    ``payments.abandon_cart`` before the bank stored it, and a late
    ``send_with_mandates`` of the same cart arrived (HTTP 409). Nothing was
    held, sent or written. Mint a new cart (new seed) to retry. (B-35.)"""

    code = "UP3_CART_ABANDONED"


class UP3EvidenceReused(UP3Error):
    """UP3_EVIDENCE_REUSED — one code confirms exactly one send (HTTP 409).

    The cart's ``chat_session_pin_v1`` act (``session_id_hash`` + ``verified_at``)
    already confirmed ANOTHER cart the bank stored for this service. Nothing was
    held, sent or written. Ask the user for their code again and mint a new cart
    (new seed) with the fresh check. A retry of the SAME cart (same seed) is not
    this error: it answers 200 with the stored outcome. (B-104, 0.3.43.)"""

    code = "UP3_EVIDENCE_REUSED"


# Map error code strings -> exception classes for http_client error handling.
UP3_ERROR_CODE_MAP: dict[str, type[UP3Error]] = {
    "UP3_EVIDENCE_REUSED": UP3EvidenceReused,
    "UP3_MANDATE_REQUIRED": UP3MandateRequired,
    "UP3_EXECUTION_MODE_MISMATCH": UP3ExecutionModeMismatch,
    "UP3_CART_ABANDONED": UP3CartAbandoned,
    "UP3_PAYER_MISMATCH": UP3PayerMismatch,
    "UP3_ISSUER_MISMATCH": UP3IssuerMismatch,
    "UP3_TYPE_REQUIRED_MISSING": UP3TypeRequiredMissing,
    "UP3_SIG_INVALID": UP3SignatureInvalid,
    "UP3_KEY_NOT_REGISTERED": UP3KeyNotRegistered,
    "UP3_CHAIN_BROKEN": UP3ChainBroken,
    "UP3_EXPIRED": UP3Expired,
    "UP3_REPLAY": UP3Replay,
    "UP3_AMOUNT_EXCEEDS_INTENT": UP3AmountExceedsIntent,
    "UP3_SCHEMA_INVALID": UP3SchemaInvalid,
    "UP3_TYPE_NOT_ACCEPTED": UP3TypeNotAccepted,
    "UP3_REVISION_FIELD_DRIFT": UP3RevisionFieldDrift,
    "UP3_STATUS_INVALID": UP3StatusInvalid,
    "UP3_BENEFICIARY_DRIFT": UP3BeneficiaryDrift,
    "UP3_RAIL_DRIFT": UP3RailDrift,
    "UP3_REVISION_REGRESSION": UP3RevisionRegression,
}
