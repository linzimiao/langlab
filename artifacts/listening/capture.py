import re
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path("/data/shared/langlab/artifacts/listening")
OUT.mkdir(parents=True, exist_ok=True)
BASE = "http://127.0.0.1:5173"
ARGS = ["--no-sandbox", "--autoplay-policy=no-user-gesture-required"]


def shot(page, name, full=False):
    page.wait_for_timeout(350)
    page.screenshot(path=str(OUT / name), full_page=full)
    print("saved", name)


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path="/usr/bin/chromium", args=ARGS)
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page = ctx.new_page()
    page.goto(f"{BASE}/#/listening", wait_until="networkidle")
    page.wait_for_selector(".preview-gate", state="visible")
    page.wait_for_timeout(700)
    shot(page, "01-preview.png")

    page.get_by_role("button", name="小测", exact=True).click()
    page.wait_for_selector(".quiz-card", state="visible")
    page.locator(".quiz-option").first.click()
    page.wait_for_timeout(500)
    shot(page, "03-preview-quiz.png")

    page.get_by_role("button", name="跳过预看", exact=True).click()
    page.locator(".skip-panel select").select_option("just_listen")
    page.get_by_role("button", name="确认跳过", exact=True).click()
    page.wait_for_selector(".media-stage", state="visible")
    page.wait_for_selector("video", state="attached")
    page.wait_for_timeout(1200)
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(400)
    shot(page, "02-player-viewport.png")
    shot(page, "02-player.png", full=True)

    page.get_by_role("button", name="1.5x", exact=True).click()
    page.get_by_role("button", name="双语", exact=True).click()
    page.get_by_role("tab", name=re.compile("^词")).click()
    page.wait_for_timeout(600)
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(400)
    shot(page, "04-player-viewport.png")
    target = page.locator(".align-row", has_text="commitment").first
    if target.count() == 0:
        target = page.locator(".align-row").first
    target.click()
    page.wait_for_timeout(2200)
    loop_chip = page.locator(".chip-loop").inner_text()
    print("loop chip:", loop_chip.replace("\n", " "))
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(400)
    shot(page, "05-player-loop.png")

    page.get_by_role("button", name="音频", exact=True).click()
    page.wait_for_timeout(900)
    page.get_by_role("tab", name=re.compile("^句子")).click()
    page.wait_for_timeout(300)
    page.locator(".align-row").nth(1).click()
    page.wait_for_timeout(2600)
    print("audio loop chip:", page.locator(".chip-loop").inner_text().replace("\n", " "))
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(400)
    shot(page, "07-audio-loop.png")

    page.get_by_role("tab", name=re.compile("^词")).click()
    page.wait_for_timeout(500)
    shot(page, "08-word-level.png")

    page.goto(f"{BASE}/#/reading", wait_until="networkidle")
    page.wait_for_timeout(800)
    shot(page, "06-reading.png")

    page.goto(f"{BASE}/#/writing", wait_until="networkidle")
    page.wait_for_timeout(800)
    shot(page, "06-writing.png")

    page.goto(f"{BASE}/#/speaking", wait_until="networkidle")
    page.wait_for_timeout(800)
    shot(page, "06-speaking.png")

    ctx.close()

    mctx = browser.new_context(
        viewport={"width": 390, "height": 844},
        device_scale_factor=2,
        is_mobile=True,
        has_touch=True,
    )
    mp = mctx.new_page()
    mp.goto(f"{BASE}/#/listening", wait_until="networkidle")
    mp.wait_for_selector(".preview-gate", state="visible")
    mp.wait_for_timeout(700)
    shot(mp, "09-mobile-preview.png")
    mctx.close()
    browser.close()
print("done")
