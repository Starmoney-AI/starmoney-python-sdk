"""
StarMoney Python SDK - HTTP Client

Async HTTP client wrapper for StarMoney API with automatic authentication,
error handling, and correlation ID generation.
"""

import re
import uuid
from typing import Any, Optional

import httpx

from .auth import AuthManager
from .correlation import get_correlation_id
from .exceptions import (
    UP3_ERROR_CODE_MAP,
    AccountNotPayableError,
    APIError,
    AuthenticationError,
    BankUnavailableError,
    BeneficiaryAddLimitReachedError,
    DuplicateResourceError,
    FeeFundsInsufficientError,
    FundingRailChangedError,
    InvalidIBANError,
    InvalidPhoneError,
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
    PreKycMonthlyCeilingExceededError,
    PreKycTotalCeilingExceededError,
    RateLimitError,
    RecipientLimitReachedError,
    ProfileConsentRequiredError,
    SelfTransferNotAllowedError,
    ServerError,
    UP3Error,
    ValidationError,
)


class HTTPClient:
    """
    Async HTTP client for StarMoney API.

    Handles:
    - Automatic JWT authentication
    - Correlation ID generation for tracing
    - Error response mapping to domain exceptions
    - Request/response logging
    """

    def __init__(
        self,
        base_url: str,
        auth: AuthManager,
        timeout: int = 30,
        follow_redirects: bool = True,
    ):
        """
        Initialize HTTP client.

        Args:
            base_url: Base URL for StarMoney API (e.g., 'http://localhost:8000/starmoney/v1')
            auth: Authentication manager for JWT tokens
            timeout: Request timeout in seconds
        """
        self.base_url = base_url.rstrip("/")
        self.auth = auth
        self.timeout = timeout
        # Follow redirects by default so SDK consumers don't get 307 responses
        self.follow_redirects = follow_redirects
        self._client: Optional[httpx.AsyncClient] = None

    async def __aenter__(self) -> "HTTPClient":
        """Async context manager entry."""
        self._client = httpx.AsyncClient(
            timeout=self.timeout, follow_redirects=self.follow_redirects
        )
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Async context manager exit."""
        if self._client:
            await self._client.aclose()

    def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self.timeout, follow_redirects=self.follow_redirects
            )
        return self._client

    def _add_headers(
        self, headers: Optional[dict[str, str]], user_id: Optional[str] = None
    ) -> dict[str, str]:
        """
        Add authentication and correlation ID headers.

        Args:
            headers: Existing headers (or None)
            user_id: Optional user ID for user-scoped auth

        Returns:
            Combined headers with auth and correlation ID
        """
        final_headers = headers.copy() if headers else {}

        # Add authentication
        auth_header = self.auth.get_auth_header(user_id)
        final_headers.update(auth_header)

        # Correlation ID for request tracing. Order: an explicit header from the
        # caller, else the per-turn id set with `starmoney.correlation_id(...)`,
        # else a fresh uuid4.
        if not any(k.lower() == "x-correlation-id" for k in final_headers):
            final_headers["X-Correlation-ID"] = get_correlation_id() or str(uuid.uuid4())

        return final_headers

    def _handle_error(self, response: httpx.Response) -> None:
        """
        Map HTTP error responses to domain exceptions.

        Args:
            response: HTTP response object

        Raises:
            Appropriate APIError subclass based on status code
        """
        try:
            error_data = response.json()
            message = error_data.get("detail", response.text)
        except Exception:
            message = response.text or f"HTTP {response.status_code} error"
            error_data = {}

        # `detail` may be a structured object: {"message": ..., "error_code": ...}
        # (beneficiary IBAN/duplicate errors use this shape). Pull the code up
        # and reduce `message` to the human string so exceptions read cleanly.
        detail_code: Optional[str] = None
        if isinstance(message, dict):
            detail_code = message.get("error_code")
            message = message.get("message") or message.get("detail") or str(message)

        # A machine-readable error_code the server may return, either top-level
        # or nested in `detail`. Used to raise a specific exception regardless
        # of the (sometimes coarse) HTTP status.
        error_code = None
        if isinstance(error_data, dict):
            error_code = error_data.get("error_code") or detail_code
        if error_code == "INVALID_IBAN":
            raise InvalidIBANError(message, error_data, response.status_code)
        if error_code == "PHONE_COUNTRY_NOT_SUPPORTED":
            raise PhoneCountryNotSupportedError(response.status_code, message, error_data)
        if error_code == "INVALID_PHONE":
            raise InvalidPhoneError(response.status_code, message, error_data)
        if error_code == "PROFILE_CONSENT_REQUIRED":
            raise ProfileConsentRequiredError(response.status_code, message, error_data)
        if error_code == "SELF_TRANSFER_NOT_ALLOWED":
            raise SelfTransferNotAllowedError(response.status_code, message, error_data)
        if error_code == "BENEFICIARY_ADD_LIMIT_REACHED":
            raise BeneficiaryAddLimitReachedError(response.status_code, message, error_data)
        if error_code in ("DUPLICATE_BENEFICIARY", "BENEFICIARY_ACCOUNT_CLOSED"):
            raise DuplicateResourceError(response.status_code, message, error_data)
        if error_code == "PRE_KYC_MONTHLY_CEILING_EXCEEDED":
            raise PreKycMonthlyCeilingExceededError(response.status_code, message, error_data)
        if error_code == "PRE_KYC_TOTAL_CEILING_EXCEEDED":
            raise PreKycTotalCeilingExceededError(response.status_code, message, error_data)
        if error_code == "RECIPIENT_LIMIT_REACHED":
            raise RecipientLimitReachedError(response.status_code, message, error_data)
        if error_code == "PRE_KYC_CEILING_EXCEEDED":
            raise PreKycCeilingExceededError(response.status_code, message, error_data)
        if error_code == "NO_VIBAN_ACCOUNT":
            raise NoVibanAccountError(response.status_code, message, error_data)
        if error_code == "ACCOUNT_NOT_PAYABLE":
            raise AccountNotPayableError(response.status_code, message, error_data)
        if error_code == "LEDGER_UNAVAILABLE":
            raise LedgerUnavailableError(response.status_code, message, error_data)
        if error_code == "LINKED_ACCOUNT_REFERENCE_MISSING":
            raise LinkedAccountReferenceMissingError(response.status_code, message, error_data)
        if error_code == "LINKED_ACCOUNT_REJECTED":
            raise LinkedAccountRejectedError(response.status_code, message, error_data)
        if error_code == "BANK_UNAVAILABLE":
            raise BankUnavailableError(response.status_code, message, error_data)
        if error_code == "LINKABLE_ACCOUNT_NOT_FOUND":
            raise LinkableAccountNotFoundError(response.status_code, message, error_data)
        if error_code == "LINK_VERIFICATION_FAILED":
            raise LinkVerificationFailedError(response.status_code, message, error_data)
        if error_code == "INSTITUTION_ALREADY_LINKED":
            raise InstitutionAlreadyLinkedError(response.status_code, message, error_data)
        if error_code == "LINK_LIMIT_REACHED":
            raise LinkLimitReachedError(response.status_code, message, error_data)
        if error_code == "LINK_NOT_FOUND":
            raise LinkNotFoundError(response.status_code, message, error_data)
        if error_code == "LINK_ID_REQUIRED":
            raise LinkIdRequiredError(response.status_code, message, error_data)
        if error_code == "LINK_IN_USE":
            raise LinkInUseError(response.status_code, message, error_data)
        if error_code == "LINKED_FUNDING_NOT_ALLOWED":
            raise LinkedFundingNotAllowedError(response.status_code, message, error_data)
        if error_code == "FEE_FUNDS_INSUFFICIENT":
            raise FeeFundsInsufficientError(response.status_code, message, error_data)
        if error_code == "FUNDING_RAIL_CHANGED":
            raise FundingRailChangedError(response.status_code, message, error_data)

        # Check for UP3 error codes embedded in the detail string or error_code field.
        # The API returns UP3_* codes in either `detail` or an `error_code` field.
        up3_code = error_data.get("error_code") if isinstance(error_data, dict) else None
        if not up3_code and isinstance(message, str):
            # Scan the message for a UP3_* prefix (e.g. "UP3_SIG_INVALID: ...")
            for code in UP3_ERROR_CODE_MAP:
                if code in message:
                    up3_code = code
                    break
        if up3_code and up3_code in UP3_ERROR_CODE_MAP:
            exc_cls = UP3_ERROR_CODE_MAP[up3_code]
            raise exc_cls(message, error_data)
        # A UP3_* code this SDK does not know yet (a newer verifier) is still a
        # protocol refusal, never a "duplicate" or a bare APIError: surface it
        # as UP3Error with the code set, so callers can branch on `.code`.
        unknown_up3 = (
            re.search(r"\b(UP3_[A-Z_]+)\b", message) if isinstance(message, str) else None
        )
        if unknown_up3:
            exc = UP3Error(message, error_data)
            exc.code = unknown_up3.group(1)
            raise exc

        # Map HTTP status codes to domain exceptions
        if response.status_code == 400:
            raise ValidationError(response.status_code, message, error_data)
        elif response.status_code == 401:
            raise AuthenticationError(response.status_code, message, error_data)
        elif response.status_code == 404:
            raise PaymentNotFoundError(response.status_code, message, error_data)
        elif response.status_code == 409:
            raise DuplicateResourceError(response.status_code, message, error_data)
        elif response.status_code == 410:
            # 410 Gone is the UP3_EXPIRED HTTP code
            raise APIError(response.status_code, message, error_data)
        elif response.status_code == 429:
            raise RateLimitError(response.status_code, message, error_data)
        elif response.status_code >= 500:
            raise ServerError(response.status_code, message, error_data)
        else:
            raise APIError(response.status_code, message, error_data)

    async def request(
        self,
        method: str,
        path: str,
        user_id: Optional[str] = None,
        headers: Optional[dict[str, str]] = None,
        **kwargs: Any,
    ) -> httpx.Response:
        """
        Make HTTP request to StarMoney API.

        Args:
            method: HTTP method (GET, POST, etc.)
            path: API path (e.g., '/payments')
            user_id: Optional user ID for user-scoped authentication
            headers: Optional additional headers
            **kwargs: Additional arguments for httpx.request()

        Returns:
            HTTP response object

        Raises:
            APIError or subclass if request fails
        """
        client = self._get_client()
        url = f"{self.base_url}{path}"
        final_headers = self._add_headers(headers, user_id)

        response = await client.request(method, url, headers=final_headers, **kwargs)

        # Raise for error status codes
        if response.status_code >= 400:
            self._handle_error(response)

        return response

    async def get(self, path: str, user_id: Optional[str] = None, **kwargs: Any) -> httpx.Response:
        """Make GET request."""
        return await self.request("GET", path, user_id=user_id, **kwargs)

    async def post(
        self, path: str, user_id: Optional[str] = None, **kwargs: Any
    ) -> httpx.Response:
        """Make POST request."""
        return await self.request("POST", path, user_id=user_id, **kwargs)

    async def put(self, path: str, user_id: Optional[str] = None, **kwargs: Any) -> httpx.Response:
        """Make PUT request."""
        return await self.request("PUT", path, user_id=user_id, **kwargs)

    async def patch(self, path: str, user_id: Optional[str] = None, **kwargs: Any) -> httpx.Response:
        """PATCH request"""
        return await self.request("PATCH", path, user_id=user_id, **kwargs)

    async def delete(
        self, path: str, user_id: Optional[str] = None, **kwargs: Any
    ) -> httpx.Response:
        """Make DELETE request."""
        return await self.request("DELETE", path, user_id=user_id, **kwargs)

    async def close(self) -> None:
        """Close HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None
