from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://user:password@localhost:5432/paysplit"
    supabase_jwt_secret: str = ""
    paystack_secret_key: str = ""
    dojah_app_id: str = ""
    dojah_secret_key: str = ""
    cron_secret: str = "change-me"


settings = Settings()
