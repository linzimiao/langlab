"""Capture v0.3 stage 3 speaking attempts and scoring evidence.

Run with the API on :8000 and Vite on :5173:

    python3 artifacts/v0.3/capture_stage3.py

Uses Chromium's fake microphone so the full record -> score -> self-assess ->
compare flow runs without a physical device. The fake capture file is the
local Segment 01 demo WAV, which is also the reference material.
"""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = "http://127.0.0.1:5173"
OUT = Path(__file__).resolve().parent
FAKE_AUDIO = "/data/shared/langlab/web/public/media/demo/seg01/seg01_16k_mono.wav"


def shot(page: Page, name: str) -> None:
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(300)
    page.screenshot(path=str(OUT / name), full_page=True)
    print("saved", name)


def record(page: Page, seconds: float) -> None:
    page.get_by_role("button", name="开始录音").click()
    page.wait_for_selector(".record-badge.recording", timeout=15000)
    page.wait_for_timeout(int(seconds * 1000))
    page.locator(".record-stop").click()
    page.wait_for_selector(".record-badge.ready", timeout=30000)


def submit(page: Page) -> None:
    page.get_by_role("button", name="提交评分").click()
    page.wait_for_selector(".speaking-score-panel", timeout=30000)
    page.wait_for_timeout(600)


def main() -> None:
    errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path="/usr/bin/chromium",
            args=[
                "--no-sandbox",
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
                f"--use-file-for-fake-audio-capture={FAKE_AUDIO}",
                "--autoplay-policy=no-user-gesture-required",
            ],
        )
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        context.grant_permissions(["microphone"])
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))

        page.goto(f"{BASE}/#/speaking", wait_until="domcontentloaded")
        page.wait_for_selector(".practice-text", timeout=30000)
        page.wait_for_timeout(900)

        speaking_nav = page.locator(".nav-item", has_text="口语")
        assert "MVP" in speaking_nav.inner_text()
        assert page.locator(".feature-chart path").count() == 2
        print("reference:", page.locator(".practice-text").inner_text())

        page.get_by_role("button", name="播放参考").click()
        page.get_by_role("button", name="停止").wait_for(state="visible", timeout=5000)
        page.wait_for_timeout(450)
        assert page.get_by_role("button", name="重新播放").count() == 1
        page.get_by_role("button", name="停止").click()
        shot(page, "stage3-01-speaking-reference.png")

        page.get_by_role("button", name="倒放 实验").click()
        page.wait_for_selector(".mode-btn.active", timeout=5000)
        page.wait_for_timeout(900)
        assert "REVERSED" in page.locator(".speaking-clip-panel .eyebrow").inner_text()
        page.get_by_role("button", name="播放倒放参考").click()
        page.wait_for_timeout(450)
        assert page.get_by_role("button", name="重新播放").count() == 1
        page.get_by_role("button", name="停止").click()
        shot(page, "stage3-02-speaking-reverse.png")

        page.get_by_role("button", name="正放").click()
        page.wait_for_timeout(900)
        assert "FORWARD" in page.locator(".speaking-clip-panel .eyebrow").inner_text()

        record(page, 2.4)
        submit(page)

        overall = float(page.locator(".score-big").inner_text())
        assert 0 <= overall <= 100, overall
        assert page.locator(".dimension-row").count() == 4
        assert page.locator(".feedback-card").count() == 1, "first attempt must give one improvement point"
        assert page.locator(".chip", has_text="置信度").count() == 1
        print("forward score:", overall)

        page.get_by_role("button", name="采纳建议").click()
        page.wait_for_timeout(400)
        assert page.get_by_role("button", name="采纳建议").is_disabled()

        page.locator(".rating-btn", has_text="4").click()
        page.wait_for_timeout(400)
        page.get_by_role("button", name="看对比").click()
        page.wait_for_timeout(700)
        assert page.locator(".compare-panel").count() == 1
        assert page.locator(".heat-word").count() >= 5
        print("compare words:", page.locator(".heat-word").count())

        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / "stage3-03-speaking-score-compare.png"), full_page=True)
        print("saved stage3-03-speaking-score-compare.png")

        page.get_by_role("button", name="倒放 实验").click()
        page.wait_for_timeout(900)
        record(page, 2.4)
        submit(page)
        assert page.locator(".score-head .eyebrow", has_text="REVERSE").count() == 1
        assert page.locator(".feedback-hold").count() == 1, "second attempt should throttle feedback"
        print("reverse score:", page.locator(".score-big").inner_text())

        assert page.locator(".history-row").count() == 2
        page.locator(".history-row").first.click()
        page.wait_for_timeout(700)
        assert page.locator(".speaking-score-panel").count() == 1
        shot(page, "stage3-04-speaking-reverse-attempt.png")

        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(f"{BASE}/#/speaking", wait_until="domcontentloaded")
        page.wait_for_selector(".practice-text", timeout=30000)
        page.wait_for_timeout(900)
        assert page.locator(".speaking-toolbar select").count() == 3
        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        print("mobile horizontal overflow px:", overflow)
        assert overflow <= 8, overflow
        shot(page, "stage3-05-speaking-mobile.png")

        page.wait_for_timeout(1200)
        assert not errors, errors
        context.close()
        browser.close()
    print("all stage 3 UI assertions passed")


if __name__ == "__main__":
    main()
