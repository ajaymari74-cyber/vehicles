"""PaymentProvider abstraction (Dummy gateway now, Razorpay-ready)."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
import uuid


@dataclass
class PaymentResult:
    success: bool
    transaction_id: str
    provider: str
    method: str
    raw_payload: dict


class PaymentProvider(ABC):
    """Abstract payment provider interface."""

    @abstractmethod
    def charge(self, *, amount: Decimal, method: str, reference: str) -> PaymentResult:
        raise NotImplementedError

    @abstractmethod
    def refund(self, *, transaction_id: str, amount: Decimal) -> PaymentResult:
        raise NotImplementedError


class DummyPaymentProvider(PaymentProvider):
    """Simulated gateway for development & demo checkouts."""

    def charge(self, *, amount: Decimal, method: str, reference: str) -> PaymentResult:
        txn_id = f"TXN-DUMMY-{uuid.uuid4().hex[:10].upper()}"
        return PaymentResult(
            success=True,
            transaction_id=txn_id,
            provider="dummy",
            method=method,
            raw_payload={"reference": reference, "mode": "simulated", "amount": str(amount)},
        )

    def refund(self, *, transaction_id: str, amount: Decimal) -> PaymentResult:
        refund_id = f"REF-DUMMY-{uuid.uuid4().hex[:10].upper()}"
        return PaymentResult(
            success=True,
            transaction_id=refund_id,
            provider="dummy",
            method="refund",
            raw_payload={"original_txn": transaction_id, "amount": str(amount)},
        )


def get_payment_provider(name: str = "dummy") -> PaymentProvider:
    return DummyPaymentProvider()
