#!/usr/bin/env python3
"""
Grocery agent entry point.

Usage:
  python run.py           # poll continuously (default: every 60s)
  python run.py --once    # process one batch and exit (good for cron / testing)
"""

import logging
import sys
import time

import anthropic
from dotenv import load_dotenv

load_dotenv()

from grocery_agent.config import load_config
from grocery_agent.email_handler import (
    fetch_trigger_emails,
    mark_as_read,
    send_reply,
)
from grocery_agent.freshdirect import fill_cart, format_cart_results
from grocery_agent.menu_planner import format_menu_email, generate_weekly_menu
from grocery_agent.shopping_list import extract_shopping_list, format_shopping_list_email

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

TRIGGER_PHRASE = "build my grocery list"


def _extract_preferences(body: str) -> str:
    """Return any text in the email body that follows the trigger phrase."""
    idx = body.lower().find(TRIGGER_PHRASE)
    if idx == -1:
        return ""
    remainder = body[idx + len(TRIGGER_PHRASE):].strip().lstrip(".,!?\n\r ")
    return remainder


def process_email(msg, cfg) -> None:
    logger.info("Processing trigger email — subject: '%s'", msg.subject)

    preferences = _extract_preferences(msg.body)
    if preferences:
        logger.info("Extra preferences: %s", preferences)

    client = anthropic.Anthropic(api_key=cfg.anthropic_api_key)

    # 1 — Generate weekly menu
    logger.info("Generating weekly menu with Claude…")
    menu = generate_weekly_menu(client, cfg.anthropic_model, preferences)
    menu_section = format_menu_email(menu)

    # 2 — Extract shopping list
    logger.info("Extracting shopping list with Claude…")
    items = extract_shopping_list(client, cfg.anthropic_model, menu)
    list_section = format_shopping_list_email(items)

    # 3 — Fill FreshDirect cart
    mode = "DRY RUN" if cfg.dry_run else "LIVE"
    logger.info("Filling FreshDirect cart [%s] — %d items…", mode, len(items))
    cart_results = fill_cart(
        items=items,
        email=cfg.freshdirect_email,
        password=cfg.freshdirect_password,
        headless=cfg.freshdirect_headless,
        dry_run=cfg.dry_run,
    )
    cart_section = format_cart_results(cart_results)

    # 4 — Send reply
    body = "\n\n" + ("-" * 42 + "\n\n").join([menu_section, list_section, cart_section])
    send_reply(
        smtp_host=cfg.smtp_host,
        smtp_port=cfg.smtp_port,
        smtp_user=cfg.smtp_user,
        smtp_password=cfg.smtp_password,
        to_addr=cfg.notify_email or msg.from_addr,
        subject=f"Re: {msg.subject}",
        body=body,
        in_reply_to=msg.message_id,
    )
    logger.info("Done — reply sent.")


def run_once(cfg) -> None:
    emails = fetch_trigger_emails(
        host=cfg.imap_host,
        port=cfg.imap_port,
        user=cfg.imap_user,
        password=cfg.imap_password,
        ssl_enabled=cfg.imap_ssl,
        trigger_from=cfg.trigger_from_email,
    )

    if not emails:
        logger.info("No trigger emails found.")
        return

    for msg in emails:
        try:
            process_email(msg, cfg)
            mark_as_read(
                host=cfg.imap_host,
                port=cfg.imap_port,
                user=cfg.imap_user,
                password=cfg.imap_password,
                ssl_enabled=cfg.imap_ssl,
                uid=msg.uid,
            )
        except Exception:
            logger.exception("Failed to process email uid=%s", msg.uid)


def run(cfg) -> None:
    logger.info(
        "Grocery agent started. Polling every %ds. Trigger phrase: '%s'",
        cfg.poll_interval,
        TRIGGER_PHRASE,
    )
    while True:
        try:
            run_once(cfg)
        except Exception:
            logger.exception("Unexpected error during poll cycle")
        time.sleep(cfg.poll_interval)


if __name__ == "__main__":
    cfg = load_config()
    if "--once" in sys.argv:
        run_once(cfg)
    else:
        run(cfg)
