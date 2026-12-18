"""Explicit offline/manual adapters. These never claim payment or delivery succeeded."""
from app.adapters.base import FulfillmentAdapter

class ManualFulfillmentAdapter(FulfillmentAdapter):
    async def deliver(self,sku:str,recipient:str,idempotency_key:str)->dict:
        return {"status":"awaiting_admin","delivered":False,"sku":sku,"recipient":recipient,
                "reference":idempotency_key,"message":"Manual action required; no external delivery was attempted."}

class ManualModeRequired(RuntimeError):
    pass

class ManualPaymentAdapter:
    async def create_payment(self,amount_minor:int,currency:str,idempotency_key:str):
        raise ManualModeRequired("No payment provider is configured; use wallet funds or create a manual deposit request.")
    async def verify_webhook(self,payload:bytes,signature:str):
        raise ManualModeRequired("No payment provider is configured; webhooks are not accepted.")
