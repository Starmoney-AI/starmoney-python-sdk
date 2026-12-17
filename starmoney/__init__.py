"""
StarMoney Python SDK

Official async Python client for StarMoney Bank API.

Quick Start:
    ```python
    from starmoney import StarmoneyClient

    async with StarmoneyClient(
        jwt_secret="your-secret",
        issuer="your-service",
        up3_secret="your-up3-secret",  # same as jwt_secret in v0.1
    ) as client:
        # Open a StarMoney account (home vIBAN provisioned inline by create)
        account = await client.accounts.create(
            ..., viban_tenant_slug="solarbox",
        )
        if account["account_state"] == "active_pre_kyc":
            viban = account["account_reference"]

        # Send payment with UP3 mandate chain
        result = await client.payments.send_with_mandates(
            user_id=user_id,
            amount_minor=5000,
            currency="XOF",
            beneficiary_iban="SN12K00100152000025690007542",
            beneficiary_name="Fatou Ndiaye",
            description="send 5000 XOF to Fatou",
            user_ref="whatsapp:+221771234567",
            # rail is selected server-side (ADR-001) — no rail_name needed.
        )

        # Deferred transfer
        dt = await client.deferred_transfers.send(
            client_transaction_id="dt-abc-123",
            recipient_handle="+221770000000",
            amount_minor=10000,
        )
    ```

Webhook Validation:
    ```python
    from starmoney.webhooks import WebhookEvent, WebhookValidator

    validator = WebhookValidator(webhook_secret="your-secret")
    event = validator.parse_webhook(payload, signature)
    if event["event_type"] == WebhookEvent.PAYMENT_RECEIVED:
        ...
    ```
"""

from .client import StarmoneyClient
from .correlation import correlation_id
from .exceptions import (  # UP3 typed exceptions
    AccountNotPayableError,
    APIError,
    AuthenticationError,
    BankUnavailableError,
    DuplicateResourceError,
    FeeFundsInsufficientError,
    FundingRailChangedError,
    InvalidIBANError,
    InvalidPhoneError,
    InvalidSignatureError,
    LedgerUnavailableError,
    LinkableAccountNotFoundError,
    LinkedAccountReferenceMissingError,
    LinkedAccountRejectedError,
    InstitutionAlreadyLinkedError,
    LinkIdRequiredError,
    LinkInUseError,
    LinkedFundingNotAllowedError,
    LinkLimitReachedError,
    LinkNotFoundError,
    LinkVerificationFailedError,
    NoVibanAccountError,
    PaymentNotFoundError,
    PhoneCountryNotSupportedError,
    PreKycCeilingExceededError,
    QuoteBreakdownMissingError,
    PreKycMonthlyCeilingExceededError,
    PreKycTotalCeilingExceededError,
    ProfileConsentRequiredError,
    RateLimitError,
    RecipientLimitReachedError,
    ServerError,
    StarmoneyError,
    UP3AmountExceedsIntent,
    UP3BeneficiaryDrift,
    UP3CartAbandoned,
    UP3ChainBroken,
    UP3Error,
    UP3EvidenceReused,
    UP3ExecutionModeMismatch,
    UP3Expired,
    UP3IssuerMismatch,
    UP3KeyNotRegistered,
    UP3MandateRequired,
    UP3PayerMismatch,
    UP3RailDrift,
    UP3Replay,
    UP3RevisionFieldDrift,
    UP3RevisionRegression,
    UP3SchemaInvalid,
    UP3SignatureInvalid,
    UP3StatusInvalid,
    UP3TypeNotAccepted,
    UP3TypeRequiredMissing,
    ValidationError,
)
from .quote_breakdown import breakdown_problems, deferred_quote_of, require_quote_breakdown
from .resources.payments import CartAbandonment, StoredMandates
from .resources.health import ComponentHealth, DeepHealth
from .resources.recipients import RecipientCheck
from .statuses import (
    AccountState,
    AccountStatus,
    AccountType,
    DeferredTransferStatus,
    HolderStatus,
    PaymentResponseStatus,
    VerificationStatus,
)
from .transfer_history import TransferDirection, TransferHistoryPage, TransferHistoryRow
from .webhooks.events import WebhookEvent
from .webhooks.payloads import (
    AccountKycReviewRequiredPayload,
    AccountKycVerifiedPayload,
    AccountLifecyclePayload,
    AccountOpenedPayload,
    ProfileUpdatedPayload,
    DeferredTransferCancelledPayload,
    DeferredTransferClosedPayload,
    DeferredTransferExpiredPayload,
    DeferredTransferFailedPayload,
    DeferredTransferSentPayload,
    DeferredTransferSettledPayload,
    Debit,
    DebitAccount,
    DebitLine,
    DebitLineKind,
    FeeLine,
    FeeRefundLine,
    FeeRefundMarker,
    FeeSegment,
    FeeSource,
    FundingRail,
    FundsOutcome,
    PaymentBankStatusPayload,
    PaymentFailureReason,
    PaymentFeeRefundedPayload,
    PaymentInitiatedPayload,
    PaymentRailFailedPayload,
    PaymentReceivedPayload,
    PaymentReversedPayload,
)
from .webhooks.validator import WebhookValidator

# Single source of truth: derive the version from the installed distribution
# metadata (populated from pyproject.toml at build/install time) so __version__
# can never drift from the packaged version. A hardcoded dunder previously went
# stale when pyproject was bumped but this line wasn't. The fallback only fires
# when running from an uninstalled source tree.
try:
    from importlib.metadata import PackageNotFoundError
    from importlib.metadata import version as _pkg_version

    __version__ = _pkg_version("starmoney-python")
except PackageNotFoundError:  # running from an uninstalled source checkout
    __version__ = "0.0.0+source"
__all__ = [
    "QuoteBreakdownMissingError",
    "breakdown_problems",
    "deferred_quote_of",
    "require_quote_breakdown",
    "PaymentResponseStatus",
    "AccountState",
    "HolderStatus",
    "AccountStatus",
    "VerificationStatus",
    "AccountType",
    "DeferredTransferStatus",
    "StarmoneyClient",
    "correlation_id",
    "WebhookValidator",
    "WebhookEvent",
    "DeferredTransferSentPayload",
    "DeferredTransferSettledPayload",
    "DeferredTransferClosedPayload",
    "DeferredTransferFailedPayload",
    "DeferredTransferExpiredPayload",
    "DeferredTransferCancelledPayload",
    "PaymentInitiatedPayload",
    "PaymentRailFailedPayload",
    "PaymentBankStatusPayload",
    "PaymentFeeRefundedPayload",
    "PaymentReceivedPayload",
    "PaymentReversedPayload",
    "AccountLifecyclePayload",
    "ProfileUpdatedPayload",
    "AccountOpenedPayload",
    "AccountKycVerifiedPayload",
    "AccountKycReviewRequiredPayload",
    "FeeLine",
    "Debit",
    "DebitAccount",
    "DebitLine",
    "DebitLineKind",
    "FeeSource",
    "FeeSegment",
    "FundingRail",
    "RecipientCheck",
    "DeepHealth",
    "ComponentHealth",
    "CartAbandonment",
    "StoredMandates",
    "FundsOutcome",
    "PaymentFailureReason",
    "FeeRefundMarker",
    "FeeRefundLine",
    "TransferDirection",
    "TransferHistoryPage",
    "TransferHistoryRow",
    # Base exceptions
    "StarmoneyError",
    "APIError",
    "AuthenticationError",
    "ValidationError",
    "PaymentNotFoundError",
    "DuplicateResourceError",
    "InvalidIBANError",
    "InvalidPhoneError",
    "PhoneCountryNotSupportedError",
    "PreKycCeilingExceededError",
    "PreKycMonthlyCeilingExceededError",
    "PreKycTotalCeilingExceededError",
    "ProfileConsentRequiredError",
    "RecipientLimitReachedError",
    "RateLimitError",
    "ServerError",
    "NoVibanAccountError",
    "AccountNotPayableError",
    "LedgerUnavailableError",
    "LinkedAccountReferenceMissingError",
    "LinkedAccountRejectedError",
    "BankUnavailableError",
    "LinkableAccountNotFoundError",
    "LinkVerificationFailedError",
    "InstitutionAlreadyLinkedError",
    "LinkLimitReachedError",
    "LinkNotFoundError",
    "LinkIdRequiredError",
    "LinkInUseError",
    "LinkedFundingNotAllowedError",
    "FundingRailChangedError",
    "FeeFundsInsufficientError",
    "InvalidSignatureError",
    # UP3 exceptions
    "UP3Error",
    "UP3AmountExceedsIntent",
    "UP3BeneficiaryDrift",
    "UP3CartAbandoned",
    "UP3ChainBroken",
    "UP3EvidenceReused",
    "UP3ExecutionModeMismatch",
    "UP3Expired",
    "UP3KeyNotRegistered",
    "UP3RailDrift",
    "UP3Replay",
    "UP3MandateRequired",
    "UP3PayerMismatch",
    "UP3IssuerMismatch",
    "UP3TypeRequiredMissing",
    "UP3RevisionFieldDrift",
    "UP3RevisionRegression",
    "UP3SchemaInvalid",
    "UP3SignatureInvalid",
    "UP3StatusInvalid",
    "UP3TypeNotAccepted",
]
