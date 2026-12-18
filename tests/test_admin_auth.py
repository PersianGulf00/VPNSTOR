import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.admin import db
from app.core.config import settings
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.db.models import Base,User,MenuButton
@pytest.fixture
async def session():
    engine=create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as c: await c.run_sync(Base.metadata.create_all)
    maker=async_sessionmaker(engine,expire_on_commit=False)
    async with maker() as s:
        s.add_all([User(telegram_id=77),MenuButton(key="shop",label="فروشگاه",style="primary",sort_order=0,active=True,wide=True)]);await s.commit();yield s
    await engine.dispose()
@pytest.mark.asyncio
async def test_admin_api_requires_token_and_accepts_configured_token(session,monkeypatch):
    async def override_db(): yield session
    app.dependency_overrides[db]=override_db
    monkeypatch.setattr(settings,"admin_web_token","test-strong-secret")
    try:
        async with AsyncClient(transport=ASGITransport(app=app),base_url="http://test") as client:
            denied=await client.get("/api/admin/summary")
            assert denied.status_code==401
            allowed=await client.get("/api/admin/summary",headers={"Authorization":"Bearer test-strong-secret"})
            assert allowed.status_code==200 and allowed.json()["users"]==1
            headers={"Authorization":"Bearer test-strong-secret"}
            cat=await client.post("/api/admin/categories",json={"key":"digital","title":"خدمات دیجیتال","sort_order":1,"active":True},headers=headers)
            assert cat.status_code==200
            pid=await client.post("/api/admin/products",json={"category_id":cat.json()["id"],"sku":"sku-api","title":"سرویس","description":"","price_minor":25000,"cost_minor":12000,"stock":5,"active":True,"min_qty":1},headers=headers)
            assert pid.status_code==200
            patched=await client.patch(f"/api/admin/products/{pid.json()['id']}/inventory",json={"price_minor":28000,"stock":4},headers=headers)
            assert patched.status_code==200
            listing=await client.get("/api/admin/products",headers=headers)
            assert listing.json()[0]["price_minor"]==28000 and listing.json()[0]["stock"]==4
            blocked=await client.post("/api/admin/users/1/block",json={"blocked":True},headers=headers)
            assert blocked.status_code==200
            menu=await client.get("/api/admin/menu",headers=headers)
            assert menu.status_code==200 and menu.json()[0]["key"]=="shop"
            themed=await client.patch("/api/admin/menu/shop",json={"label":"فروشگاه ویژه","style":"success","icon_custom_emoji_id":"5368324170671202286","wide":True},headers=headers)
            assert themed.status_code==200
            assert (await client.get("/api/admin/menu",headers=headers)).json()[0]["icon_custom_emoji_id"]=="5368324170671202286"
    finally:
        app.dependency_overrides.clear()
