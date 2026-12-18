from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    bot_token: str = ""
    database_url: str = "sqlite+aiosqlite:///./vpnstor.db"
    redis_url: str = "redis://localhost:6379/0"
    admin_ids: str = ""
    shop_name: str = "فروشگاه دیجیتال"
    webhook_base_url: str = ""
    webhook_secret: str = ""
    admin_web_token: str = ""
    @property
    def admins(self) -> set[int]:
        return {int(x.strip()) for x in self.admin_ids.split(",") if x.strip().isdigit()}
settings = Settings()
