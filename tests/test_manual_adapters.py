import pytest
from app.adapters.manual import ManualFulfillmentAdapter, ManualPaymentAdapter, ManualModeRequired
@pytest.mark.asyncio
async def test_manual_fulfillment_never_claims_success():
    result=await ManualFulfillmentAdapter().deliver("premium-3m","@recipient","order-id")
    assert result["status"]=="awaiting_admin" and result["delivered"] is False
@pytest.mark.asyncio
async def test_manual_payment_fails_closed():
    with pytest.raises(ManualModeRequired): await ManualPaymentAdapter().create_payment(100,"IRT","unique")
