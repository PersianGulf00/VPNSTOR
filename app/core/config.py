from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    bot_token: str = ""
    database_url: str = "sqlite+aiosqlite:///./vpnstor.db"
    redis_url: str = "redis://localhost:6379/0"
    pg_port: int = 15432
    redis_port: int = 16379
    admin_ids: str = ""
    shop_name: str = "فروشگاه دیجیتال"
    webhook_base_url: str = ""
    webhook_secret: str = ""
    admin_web_token: str = ""
    @property
    def admins(self) -> set[int]:
        return {int(x.strip()) for x in self.admin_ids.split(",") if x.strip().isdigit()}
def resolve_service_urls(database_url:str,redis_url:str,pg_port:int,redis_port:int)->tuple[str,str]:
    # Host networking avoids Docker bridge routing on VPS providers that block inter-container traffic.
    # Databases are still bound only to loopback and use dedicated randomized ports.
    database_url=database_url.replace("@db:5432",f"@127.0.0.1:{pg_port}").replace("//db:5432",f"//127.0.0.1:{pg_port}")
    redis_url=redis_url.replace("redis://redis:6379",f"redis://127.0.0.1:{redis_port}")
    return database_url,redis_url
settings = Settings()
settings.database_url,settings.redis_url=resolve_service_urls(settings.database_url,settings.redis_url,settings.pg_port,settings.redis_port)
