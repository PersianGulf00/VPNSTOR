from abc import ABC, abstractmethod
from dataclasses import dataclass
@dataclass(frozen=True)
class PaymentIntent:
    provider_reference: str
    checkout_url: str
class PaymentAdapter(ABC):
    @abstractmethod
    async def create_payment(self, amount_minor:int, currency:str, idempotency_key:str)->PaymentIntent: ...
    @abstractmethod
    async def verify_webhook(self, payload:bytes, signature:str)->dict: ...
class FulfillmentAdapter(ABC):
    @abstractmethod
    async def deliver(self, sku:str, recipient:str, idempotency_key:str)->dict: ...
