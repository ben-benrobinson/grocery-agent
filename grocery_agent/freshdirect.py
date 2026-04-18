import asyncio
import logging
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import quote_plus

from playwright.async_api import (
    Browser,
    Page,
    TimeoutError as PWTimeout,
    async_playwright,
)

logger = logging.getLogger(__name__)

BASE_URL = "https://www.freshdirect.com"
LOGIN_URL = f"{BASE_URL}/login"
SEARCH_URL = f"{BASE_URL}/search?query="

# Ordered from most to least specific — adjust if FreshDirect redesigns
_PRODUCT_CARD_SELECTORS = [
    "[data-qa='product-card']",
    "[data-testid='product-card']",
    ".product-card",
    "[class*='ProductCell']",
    "[class*='ProductCard']",
    "[class*='product-cell']",
]

_ADD_BTN_SELECTORS = [
    "[data-qa='add-to-cart']",
    "[data-testid='add-to-cart']",
    "button[aria-label*='Add to cart' i]",
    "button[aria-label*='Add' i]",
    "button:has-text('Add to Cart')",
    "button:has-text('Add')",
    "[class*='AddToCart']",
    "[class*='add-to-cart']",
]

_NAME_SELECTORS = [
    "[data-qa='product-name']",
    "[data-testid='product-name']",
    ".product-name",
    "[class*='ProductName']",
    "h3",
    "h4",
]


@dataclass
class CartResult:
    item_name: str
    search_term: str
    quantity: str
    status: str  # "added" | "not_found" | "error" | "dry_run"
    matched_product: Optional[str] = None
    error: Optional[str] = None


async def _dismiss_overlay(page: Page) -> None:
    for selector in [
        "[data-qa='cookie-accept']",
        "button:has-text('Accept All')",
        "button:has-text('Accept')",
        "button:has-text('Got it')",
        "[aria-label='Close']",
    ]:
        try:
            await page.click(selector, timeout=2000)
            return
        except PWTimeout:
            continue


async def _login(page: Page, email: str, password: str) -> None:
    await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=30000)
    await _dismiss_overlay(page)

    await page.fill("input[type='email'], input[name='email'], #email", email)
    await page.fill("input[type='password'], input[name='password'], #password", password)
    await page.click(
        "button[type='submit'], button:has-text('Sign In'), button:has-text('Log In')"
    )

    # Wait until we navigate away from the login page
    try:
        await page.wait_for_function(
            "() => !window.location.href.includes('login')", timeout=20000
        )
    except PWTimeout:
        raise RuntimeError("Login failed — still on login page after 20s")

    logger.info("Logged in to FreshDirect")


async def _find_text(element, selectors: list[str]) -> Optional[str]:
    for sel in selectors:
        try:
            el = await element.query_selector(sel)
            if el:
                return (await el.inner_text()).strip()
        except Exception:
            continue
    return None


async def _search_and_add(page: Page, item: dict) -> CartResult:
    name = item["name"]
    search_term = item.get("search_term") or name
    quantity = item.get("quantity", "")

    try:
        url = SEARCH_URL + quote_plus(search_term)
        await page.goto(url, wait_until="domcontentloaded", timeout=25000)
        await _dismiss_overlay(page)

        # Find first product card
        card = None
        for sel in _PRODUCT_CARD_SELECTORS:
            try:
                card = await page.wait_for_selector(sel, timeout=6000)
                if card:
                    break
            except PWTimeout:
                continue

        if card is None:
            return CartResult(name, search_term, quantity, "not_found",
                              error="No products in search results")

        product_name = await _find_text(card, _NAME_SELECTORS)

        # Try to click "Add to Cart" inside the card first, then page-wide
        added = False
        for sel in _ADD_BTN_SELECTORS:
            try:
                btn = await card.query_selector(sel)
                if btn:
                    await btn.click()
                    added = True
                    break
            except Exception:
                continue

        if not added:
            for sel in _ADD_BTN_SELECTORS:
                try:
                    await page.click(sel, timeout=3000)
                    added = True
                    break
                except PWTimeout:
                    continue

        if not added:
            return CartResult(name, search_term, quantity, "error",
                              matched_product=product_name,
                              error="Could not locate 'Add to Cart' button")

        # Brief pause to avoid triggering rate limits
        await asyncio.sleep(1.5)
        return CartResult(name, search_term, quantity, "added", matched_product=product_name)

    except Exception as exc:
        logger.error("Error adding '%s': %s", name, exc)
        return CartResult(name, search_term, quantity, "error", error=str(exc))


async def _fill_cart_async(
    items: list[dict],
    email: str,
    password: str,
    headless: bool,
) -> list[CartResult]:
    results: list[CartResult] = []

    async with async_playwright() as pw:
        browser: Browser = await pw.chromium.launch(headless=headless)
        ctx = await browser.new_context(
            viewport={"width": 1280, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
        )
        page = await ctx.new_page()

        try:
            await _login(page, email, password)

            for item in items:
                logger.info("Adding: %s (%s)", item["name"], item.get("quantity", ""))
                result = await _search_and_add(page, item)
                results.append(result)
                logger.info(
                    "  -> %s  %s",
                    result.status,
                    result.matched_product or result.error or "",
                )
        finally:
            await browser.close()

    return results


def fill_cart(
    items: list[dict],
    email: str,
    password: str,
    headless: bool = True,
    dry_run: bool = False,
) -> list[CartResult]:
    if dry_run:
        logger.info("DRY RUN: %d items would be added to FreshDirect cart", len(items))
        return [
            CartResult(
                item_name=i["name"],
                search_term=i.get("search_term", i["name"]),
                quantity=i.get("quantity", ""),
                status="dry_run",
            )
            for i in items
        ]

    return asyncio.run(_fill_cart_async(items, email, password, headless))


def format_cart_results(results: list[CartResult]) -> str:
    if all(r.status == "dry_run" for r in results):
        lines = [f"DRY RUN — {len(results)} items would be added to your FreshDirect cart:\n"]
        for r in results:
            lines.append(f"  - {r.item_name}  ({r.quantity})")
        return "\n".join(lines)

    added = [r for r in results if r.status == "added"]
    not_found = [r for r in results if r.status == "not_found"]
    errors = [r for r in results if r.status == "error"]

    lines = [
        "FRESHDIRECT CART\n" + "=" * 40,
        f"{len(added)} added  |  {len(not_found)} not found  |  {len(errors)} errors\n",
    ]

    if added:
        lines.append("**Added to cart:**")
        for r in added:
            matched = f"  →  {r.matched_product}" if r.matched_product else ""
            lines.append(f"  ✓  {r.item_name}  ({r.quantity}){matched}")

    if not_found:
        lines.append("\n**Not found — add manually:**")
        for r in not_found:
            lines.append(f"  ✗  {r.item_name}  ({r.quantity})")

    if errors:
        lines.append("\n**Errors:**")
        for r in errors:
            lines.append(f"  !  {r.item_name}: {r.error}")

    return "\n".join(lines)
