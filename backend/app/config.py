from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://user:password@localhost:5432/paysplit"

    supabase_url: str = ""
    supabase_jwt_secret: str = ""

    paystack_secret_key: str = ""
    paystack_webhook_secret: str = ""
    paystack_base_url: str = "https://api.paystack.co"
    paystack_preferred_bank: str = "test-bank"
    paystack_verify_charges: bool = True

    dojah_app_id: str = ""
    dojah_secret_key: str = ""
    dojah_base_url: str = "https://sandbox.dojah.io"

    kyc_max_attempts_per_day: int = 5
    # Empty by default so /cron/run-splits fails closed unless explicitly configured.
    cron_secret: str = ""
    cors_origins: str = "http://localhost:5173"

    resend_api_key: str = ""
    email_from: str = "PaySplit <no-reply@paysplit.local>"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""


settings = Settings()
