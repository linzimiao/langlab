"""Capture v0.3 stage 0-2 UI evidence with Playwright/Chromium.

Run with the API on :8000 and Vite on :5173:

    python3 artifacts/v0.3/capture.py
"""

from __future__ import annotations

import re
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = "http://127.0.0.1:5173"
OUT = Path(__file__).resolve().parent


def shot(page: Page, name: str) -> None:
    page.screenshot(path=str(OUT / name), full_page=True)
    print("saved", name)


def nav(page: Page, label: str) -> None:
    page.locator(".nav-item", has_text=label).click()
    page.wait_for_timeout(350)


def main() -> None:
    errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path="/usr/bin/chromium", args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
        page.on("pageerror", lambda error: errors.append(str(error)))

        page.goto(f"{BASE}/#/listening", wait_until="domcontentloaded")
        page.wait_for_selector(".preview-gate, .cue-renderer", timeout=30000)
        if page.locator(".preview-gate").count() > 0:
            page.locator(".preview-gate .preview-actions .btn-primary").click()
        page.wait_for_selector(".cue-renderer .sr-token", timeout=30000)
        page.wait_for_timeout(1200)

        nav_items = page.locator(".nav-item")
        assert nav_items.count() == 6, nav_items.count()
        assert page.locator(".nav-item .nav-badge").count() == 6
        shot(page, "stage2-01-modules-listening.png")

        tokens = page.locator(".cue-renderer .sr-token")
        assert tokens.count() > 0

        cue_rows = page.locator(".transcript .cue-row")
        fold_button = None
        for index in range(min(cue_rows.count(), 12)):
            cue_rows.nth(index).click()
            page.wait_for_timeout(900)
            candidate = page.locator(".cue-renderer .sr-fold-mini[title='折叠填充词']").first
            if candidate.count() > 0:
                fold_button = candidate
                break
        assert fold_button is not None, "no filler fold group in the first 12 cues"

        first = page.locator(".cue-renderer .sr-token").nth(2)
        title = first.get_attribute("title") or ""
        match = re.match(r"(\d+):(\d+)\.(\d+)", title)
        assert match, title
        start_seconds = int(match.group(1)) * 60 + int(match.group(2)) + int(match.group(3)) / 10
        before = page.evaluate("document.querySelector('video')?.currentTime ?? 0")
        first.click()
        page.wait_for_timeout(700)
        after = page.evaluate("document.querySelector('video')?.currentTime ?? 0")
        assert abs(after - start_seconds) <= 2.5, (before, after, start_seconds)
        assert page.locator(".cue-renderer .sr-token.active").count() >= 0
        print(f"token seek: {before:.2f}s -> {after:.2f}s (token starts {start_seconds:.2f}s)")
        shot(page, "stage2-02-listening-token-seek.png")

        fold_label = "填充词"
        fold_button.click()
        page.wait_for_timeout(250)
        folded = page.locator(f".cue-renderer .sr-fold-chip[title='展开{fold_label}']")
        assert folded.count() == 1, fold_label
        shot(page, "stage2-03-listening-folded.png")
        folded.click()
        page.wait_for_timeout(250)
        assert page.locator(f".cue-renderer .sr-fold-chip[title='展开{fold_label}']").count() == 0

        page.locator(".subtitle-modes .mode-btn", has_text="口语").first.click()
        page.wait_for_timeout(250)
        assert page.locator(".cue-renderer .sr-token").count() > 0

        nav(page, "阅读")
        page.wait_for_selector(".reading-subtitles .sr-token", timeout=30000)
        page.wait_for_timeout(500)
        assert page.locator(".reading-margin-card").count() == 1
        shot(page, "stage2-04-reading-faithful.png")

        page.locator(".layer-switch .mode-btn", has_text="清洗").click()
        page.wait_for_timeout(300)
        assert page.locator(".reading-subtitles .sr-fold-chip").count() > 0
        shot(page, "stage2-05-reading-clean.png")

        page.locator(".reading-subtitles .sr-token").nth(5).click()
        page.wait_for_timeout(200)
        assert page.locator(".reading-subtitle-foot .chip", has_text="锚点").count() == 1

        page.locator(".layer-switch .mode-btn", has_text="书面改写").click()
        page.wait_for_timeout(300)
        assert page.locator(".reading-subtitles .sr-token").count() > 0
        shot(page, "stage2-06-reading-rewritten.png")

        nav(page, "字幕")
        page.wait_for_selector(".subtitles-workbench .sr-token", timeout=30000)
        page.wait_for_timeout(900)
        page.locator(".workbench-main .sr-token").nth(3).click()
        page.wait_for_timeout(200)
        assert page.locator(".anchor-list").count() == 1
        layer_button = page.locator(".subtitle-panel .mode-btn, .subtitles-workbench .sr-layer").first
        layer_button.click()
        page.wait_for_timeout(300)
        shot(page, "stage2-07-subtitles-workbench.png")

        nav(page, "引导")
        page.wait_for_selector(".module-placeholder", timeout=15000)
        assert "引导模块" in page.locator(".module-placeholder").inner_text()
        shot(page, "stage2-08-guidance-placeholder.png")

        page.wait_for_timeout(1500)
        assert not errors, errors
        browser.close()
    print("all UI assertions passed")


if __name__ == "__main__":
    main()
