"""Capture v0.4 stage 4 reading evidence from the real seeded pipeline.

Run with the API on :8000 and Vite on :5173:

    python3 artifacts/v0.4/capture_stage4.py

Checks three-layer switching, arbitrary fold-group expansion, token-accurate
seek into the demo video, the comparison view and a mobile layout, then saves
screenshots next to this script.
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

API = "http://127.0.0.1:8000"
BASE = "http://127.0.0.1:5173"
OUT = Path(__file__).resolve().parent
HIDE_FOLD_KINDS = {"filler", "self_repair", "repetition"}
TEXT_FOLD_KINDS = HIDE_FOLD_KINDS | {"contraction", "linking", "weak_form"}


def get(path: str):
    with urllib.request.urlopen(f"{API}{path}") as response:
        return json.load(response)


def shot(page: Page, name: str) -> None:
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(300)
    page.screenshot(path=str(OUT / name), full_page=True)
    print("saved", name)


def wait_for_layer(page: Page, layer: str) -> None:
    page.wait_for_function(
        "layer => document.querySelector('.reading-workbench')?.dataset.layer === layer",
        arg=layer,
        timeout=15000,
    )
    page.wait_for_timeout(500)


def main() -> None:
    documents = get("/api/v1/reading/documents")
    assert documents, "no reading documents; run `make seed` first"
    document_id = documents[0]["id"]
    renders = {
        layer: get(f"/api/v1/reading/documents/{document_id}/render?layer={layer}")
        for layer in ("faithful", "clean", "written")
    }
    groups = get(f"/api/v1/reading/documents/{document_id}/fold-groups")
    comparison = get(f"/api/v1/reading/documents/{document_id}/comparison")
    kinds = [group["kind"] for group in groups]
    hidden_groups = sum(1 for kind in kinds if kind in HIDE_FOLD_KINDS)
    text_groups = sum(1 for kind in kinds if kind in TEXT_FOLD_KINDS)
    written_tokens = renders["written"]["tokens"]
    seek_token = next(
        token for token in written_tokens if token["start_ms"] >= 20000 and token["written_text"]
    )
    seek_sentence = next(
        sentence for sentence in comparison["sentences"] if sentence["ordinal"] == 12
    )

    errors: list[str] = []
    telemetry: list[int] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path="/usr/bin/chromium",
            args=[
                "--no-sandbox",
                "--autoplay-policy=no-user-gesture-required",
            ],
        )
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "console",
            lambda message: errors.append(f"console {message.type}: {message.text}")
            if message.type == "error"
            else None,
        )
        page.on(
            "response",
            lambda response: telemetry.append(response.status)
            if "/api/v1/reading/" in response.url and response.url.endswith("/events")
            else None,
        )

        page.goto(f"{BASE}/#/reading", wait_until="domcontentloaded")
        page.wait_for_selector(".reading-workbench", timeout=30000)
        page.wait_for_selector(".sr-token", timeout=30000)
        page.wait_for_function(
            "document.querySelectorAll('.sr-token').length > 100", timeout=30000
        )
        page.wait_for_timeout(1200)

        workbench = page.locator(".reading-workbench")
        assert workbench.get_attribute("data-document") == document_id
        assert page.locator("[data-layer-button]").count() == 3
        assert workbench.get_attribute("data-layer") == "faithful"
        assert page.locator(".sr-token").count() == renders["faithful"]["stats"]["visible_tokens"]
        assert page.locator(".sr-fold-chip").count() == 0
        assert page.locator(".subtitle-renderer").get_attribute("data-mode") == "faithful"
        print("faithful tokens:", page.locator(".sr-token").count())
        shot(page, "stage4-01-reading-faithful.png")

        page.locator('[data-layer-button="clean"]').click()
        wait_for_layer(page, "clean")
        assert page.locator(".subtitle-renderer").get_attribute("data-mode") == "clean"
        clean_tokens = page.locator(".sr-token").count()
        assert clean_tokens == renders["clean"]["stats"]["visible_tokens"], clean_tokens
        chips = page.locator(".sr-fold-chip")
        assert chips.count() == hidden_groups, (chips.count(), hidden_groups)
        print("clean visible tokens:", clean_tokens, "fold chips:", chips.count())
        shot(page, "stage4-02-reading-clean.png")

        before_tokens = clean_tokens
        before_chips = chips.count()
        chips.first.click()
        page.wait_for_timeout(500)
        assert page.locator(".sr-fold-chip").count() == before_chips - 1
        assert page.locator(".sr-token").count() > before_tokens
        print(
            "expanded filler fold:",
            before_chips,
            "->",
            page.locator(".sr-fold-chip").count(),
            "chips,",
            before_tokens,
            "->",
            page.locator(".sr-token").count(),
            "tokens",
        )

        page.locator('[data-layer-button="written"]').click()
        wait_for_layer(page, "written")
        assert page.locator(".subtitle-renderer").get_attribute("data-mode") == "rewritten"
        assert (
            page.locator(".sr-token").count()
            == renders["written"]["stats"]["visible_tokens"]
        )
        print("written visible tokens:", page.locator(".sr-token").count())
        shot(page, "stage4-03-reading-written.png")

        page.locator('[data-layer-button="faithful"]').click()
        wait_for_layer(page, "faithful")
        token = page.locator(f'[data-token="{seek_token["id"]}"]')
        token.scroll_into_view_if_needed()
        expected_ms = seek_token["start_ms"]
        token.click()
        page.wait_for_timeout(450)
        current = page.evaluate("document.querySelector('video')?.currentTime")
        assert current is not None
        assert abs(current * 1000 - expected_ms) <= 1500, (current, expected_ms)
        selected = page.locator('[data-testid="reading-selected-token"]')
        assert seek_token["text"] in selected.inner_text()
        print("token seek:", seek_token["text"], f"expected {expected_ms}ms", f"video {current:.3f}s")

        node = page.locator("[data-fold-group]").first
        before_state = node.get_attribute("aria-expanded")
        node.click()
        page.wait_for_timeout(300)
        assert node.get_attribute("aria-expanded") != before_state
        assert page.locator("[data-fold-group]").count() == text_groups
        scope_group = page.get_by_role("group", name="折叠组范围")
        scope_group.get_by_role("button", name="句法层级").click()
        page.wait_for_timeout(400)
        assert page.locator("[data-fold-group]").count() == sum(
            1 for kind in kinds if kind == "syntax"
        )
        scope_group.get_by_role("button", name="全部", exact=True).click()
        page.wait_for_timeout(400)
        assert page.locator("[data-fold-group]").count() == len(groups)
        print("fold tree scope: text", text_groups, "syntax", kinds.count("syntax"), "all", len(groups))

        page.locator('[data-testid="toggle-comparison"]').click()
        page.wait_for_selector(".comparison-table tbody tr", timeout=15000)
        page.wait_for_timeout(500)
        rows = page.locator(".comparison-table tbody tr")
        assert rows.count() == len(comparison["sentences"])
        row = page.locator(
            f'.comparison-table tbody tr[data-sentence-ordinal="{seek_sentence["ordinal"]}"]'
        )
        row.click()
        page.wait_for_timeout(450)
        current = page.evaluate("document.querySelector('video')?.currentTime")
        assert abs(current * 1000 - seek_sentence["start_ms"]) <= 1500, (
            current,
            seek_sentence["start_ms"],
        )
        print("comparison rows:", rows.count(), "sentence seek:", f"{current:.3f}s")
        shot(page, "stage4-04-reading-comparison.png")

        page.wait_for_timeout(1400)
        assert telemetry and any(status in (200, 201) for status in telemetry), telemetry
        assert not any(status >= 400 for status in telemetry), telemetry
        print("reading events:", telemetry)

        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(f"{BASE}/#/reading", wait_until="domcontentloaded")
        page.wait_for_selector(".reading-workbench", timeout=30000)
        page.wait_for_selector(".sr-token", timeout=30000)
        page.wait_for_timeout(1200)
        assert page.locator("[data-layer-button]").count() == 3
        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        assert overflow <= 8, overflow
        print("mobile horizontal overflow px:", overflow)
        shot(page, "stage4-05-reading-mobile.png")

        assert not errors, errors
        context.close()
        browser.close()

    print("all stage 4 UI assertions passed")


if __name__ == "__main__":
    main()
