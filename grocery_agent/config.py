import os
from dataclasses import dataclass

from .secrets import get_secret


@dataclass
class Config:
    # IMAP (receiving)
    imap_host: str
    imap_port: int
    imap_user: str
    imap_password: str
    imap_ssl: bool

    # SMTP (sending)
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str

    # Routing
    trigger_from_email: str  # only process trigger phrases from this address
    notify_email: str        # where to send the menu + cart confirmation

    # Claude
    anthropic_api_key: str
    anthropic_model: str

    # FreshDirect
    freshdirect_email: str
    freshdirect_password: str
    freshdirect_headless: bool

    # Operation
    dry_run: bool
    poll_interval: int


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def _secret_or_env(secret_id_env: str, fallback_env: str, default: str = "") -> str:
    secret_id = _env(secret_id_env)
    if secret_id:
        return get_secret(secret_id)
    return _env(fallback_env, default)


def load_config() -> Config:
    return Config(
        imap_host=_env("IMAP_HOST", "127.0.0.1"),
        imap_port=int(_env("IMAP_PORT", "993")),
        imap_user=_env("IMAP_USER"),
        imap_password=_secret_or_env("AWS_SECRET_IMAP_PASSWORD_ID", "IMAP_PASSWORD"),
        imap_ssl=_env("IMAP_SSL", "1") == "1",

        smtp_host=_env("SMTP_HOST", "127.0.0.1"),
        smtp_port=int(_env("SMTP_PORT", "587")),
        smtp_user=_env("SMTP_USER"),
        smtp_password=_secret_or_env("AWS_SECRET_SMTP_PASSWORD_ID", "SMTP_PASSWORD"),

        trigger_from_email=_env("TRIGGER_FROM_EMAIL"),
        notify_email=_env("NOTIFY_EMAIL"),

        anthropic_api_key=_secret_or_env("AWS_SECRET_ANTHROPIC_API_KEY_ID", "ANTHROPIC_API_KEY"),
        anthropic_model=_env("ANTHROPIC_MODEL", "claude-sonnet-4-6"),

        freshdirect_email=_secret_or_env("AWS_SECRET_FRESHDIRECT_EMAIL_ID", "FRESHDIRECT_EMAIL"),
        freshdirect_password=_secret_or_env("AWS_SECRET_FRESHDIRECT_PASSWORD_ID", "FRESHDIRECT_PASSWORD"),
        freshdirect_headless=_env("FRESHDIRECT_HEADLESS", "1") == "1",

        dry_run=_env("DRY_RUN", "0") == "1",
        poll_interval=int(_env("POLL_INTERVAL_SECONDS", "60")),
    )
