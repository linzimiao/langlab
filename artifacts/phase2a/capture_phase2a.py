"""Capture Phase 2A listening workspace evidence against the real seed data.

Run with the worktree API on :8010 and Vite on :5175 (VITE_API_BASE set):

    python3 artifacts/phase2a/capture_phase2a.py

Covers the sticky stage, container-only follow scrolling, click-to-seek without
page jumps, the sentence transcript with folded full text, the details drawer,
folded developer metadata, once-only onboarding, shared reading/speaking/writing
containers and the 390px mobile layout.
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

API = "http://127.0.0.1:8010"
BASE = "http://127.0.0.1:5175"
OUT = Path(__file__).resolve().parent
REPORT = OUT / "phase2a-report.json"

CHECKS: list[dict] = []
SCREENSHOTS: list[str] = []
ERRORS: list[str] = []


def get(path: str):
    with urllib.request.urlopen(f"{API}{path}") as response:
        return json.load(response)


def check(name: str, condition, detail=None) -> None:
    CHECKS.append({"name": name, "ok": bool(condition), "detail": detail})
    if not condition:
        raise AssertionError(f"{name}: {detail!r}")


def shot(page: Page, name: str, full_page: bool = True) -> None:
    path = OUT / name
    page.screenshot(path=str(path), full_page=full_page)
    SCREENSHOTS.append(name)
    print("saved", name)


def dismiss_preview(page: Page) -> None:
    start = page.get_by_role("button", name="看完了，开始精听")
    if start.count():
        start.click()
        page.wait_for_selector("text=看完了，开始精听", state="detached", timeout=15000)
    page.wait_for_selector(".stage-toolbar", timeout=30000)


def scroll_y(page: Page) -> float:
    return float(page.evaluate("window.scrollY"))


def follow_text(page: Page) -> str:
    return page.locator("[data-testid=follow-status]").inner_text()


def active_row(page: Page) -> str | None:
    row = page.locator(".sentence-row.active")
    return row.get_attribute("data-cue") if row.count() else None


def list_scroll_top(page: Page) -> float:
    return float(
        page.locator("[data-testid=sentence-list]").evaluate("el => el.scrollTop")
    )


def row_index(page: Page) -> int:
    current = active_row(page)
    rows = page.locator(".sentence-row")
    for index in range(rows.count()):
        if rows.nth(index).get_attribute("data-cue") == current:
            return index
    return -1


def main() -> None:
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    segments = get("/api/v1/listening/segments")
    segment_id = segments[0]["id"]
    player_data = get(f"/api/v1/listening/segments/{segment_id}/player")
    cues = player_data["cues"]
    anon = str(uuid.uuid4())

    report: dict = {
        "generated_at": started,
        "base_url": BASE,
        "api": API,
        "segment_id": segment_id,
        "anonymous_id": anon,
        "checks": CHECKS,
        "screenshots": SCREENSHOTS,
        "console_errors": ERRORS,
    }

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path="/usr/bin/chromium",
            args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required"],
        )
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        context.add_init_script(
            f"localStorage.setItem('langlab.anonymous_id', {json.dumps(anon)});"
        )
        page = context.new_page()

        def record_console(message):
            if message.type == "error":
                ERRORS.append(f"console: {message.text}")

        page.on("console", record_console)
        page.on("pageerror", lambda error: ERRORS.append(f"pageerror: {error}"))

        page.goto(f"{BASE}/#/listening", wait_until="domcontentloaded")
        page.wait_for_selector("[data-testid=onboarding-card]", timeout=45000)
        page.wait_for_timeout(600)

        check(
            "onboarding first visit visible",
            page.locator("[data-testid=onboarding-card]").get_attribute("data-module")
            == "listening",
        )
        check(
            "guidance rail starts collapsed",
            page.locator("[data-testid=guidance-open]").count() == 1
            and page.locator("[data-testid=guidance-sidebar]").count() == 0,
        )
        shot(page, "01-desktop-onboarding.png")

        page.locator("[data-testid=onboarding-complete]").click()
        page.wait_for_selector("[data-testid=onboarding-card]", state="detached", timeout=15000)
        dismiss_preview(page)
        page.wait_for_timeout(700)

        # --- transcript / details metadata -----------------------------------
        check(
            "no standalone full transcript",
            page.get_by_text("完整逐字稿", exact=False).count() == 0
            and page.locator(".subtitle-panel").count() == 0,
        )
        check("sentence transcript is default", page.locator("[data-testid=sentence-list]").is_visible())
        check("sentence rows rendered", page.locator(".sentence-row").count() == len(cues))
        check("stage token spacing and highlight hook", page.locator(".stage-subtitle-token").count() > 0)

        subtitle_box = page.locator(".stage-subtitle").bounding_box()
        check(
            "subtitle band fixed-height",
            subtitle_box is not None and 130 <= subtitle_box["height"] <= 200,
            subtitle_box["height"] if subtitle_box else None,
        )

        meta = page.locator("[data-testid=details-feedback]")
        check("developer metadata folded", meta.evaluate("el => el.open") is False)
        check(
            "feedback button hidden by default",
            page.locator("[data-testid=feedback-helpful]").is_hidden(),
        )
        meta.locator("summary").click()
        page.wait_for_timeout(350)
        check("developer metadata opens", meta.evaluate("el => el.open") is True)
        check("feedback button visible when opened", page.locator("[data-testid=feedback-helpful]").is_visible())
        shot(page, "02-desktop-meta-open.png")

        # --- sticky stage ----------------------------------------------------
        max_scroll = page.evaluate("document.documentElement.scrollHeight - window.innerHeight")
        target = min(240, max(40, int(max_scroll * 0.7)))
        page.evaluate(f"window.scrollTo(0, {target})")
        page.wait_for_timeout(450)
        check("page actually scrolls for sticky test", scroll_y(page) > 20, (scroll_y(page), max_scroll))
        stage_box = page.locator(".stage-sticky").bounding_box()
        side_box = page.locator(".study-side").bounding_box()
        check(
            "stage stays pinned near top",
            stage_box is not None and 50 <= stage_box["y"] <= 110,
            stage_box["y"] if stage_box else None,
        )
        check(
            "sentence column stays pinned",
            side_box is not None and 50 <= side_box["y"] <= 110,
            side_box["y"] if side_box else None,
        )
        shot(page, "03-desktop-sticky.png", full_page=False)

        # --- click to seek without page jump ---------------------------------
        page.evaluate("window.scrollTo(0, 110)")
        page.wait_for_timeout(300)
        before = scroll_y(page)
        page.locator(".sentence-row").nth(2).locator(".sentence-seek").click()
        page.wait_for_timeout(700)
        after = scroll_y(page)
        check("sentence click does not scroll page", abs(after - before) <= 3, (before, after))
        check("sentence click activates row", active_row(page) == cues[2]["id"])
        current = float(page.evaluate("document.querySelector('video')?.currentTime ?? -1"))
        check(
            "sentence click seeks to cue",
            abs(current - cues[2]["start"]) <= 1.6,
            (current, cues[2]["start"]),
        )
        focus_text = page.locator("[data-testid=selected-item]").inner_text()
        check("selected state updates", cues[2]["text"][:18] in focus_text, focus_text)

        page.locator(".stage-subtitle-token").first.click()
        page.wait_for_timeout(450)
        token_text = page.locator(".stage-subtitle-token").first.inner_text()
        focus_text = page.locator("[data-testid=selected-item]").inner_text()
        check("word token click updates selected state", token_text in focus_text, (token_text, focus_text))

        page.locator(".pc-play").click()
        page.wait_for_timeout(350)
        before = scroll_y(page)
        page.locator(".stage-play").click()
        page.wait_for_timeout(500)
        check("play does not scroll page", abs(scroll_y(page) - before) <= 3, (before, scroll_y(page)))
        check("play starts media", page.evaluate("document.querySelector('video')?.paused") is False)
        page.locator(".pc-play").click()
        page.wait_for_timeout(250)

        # --- details drawer --------------------------------------------------
        before = scroll_y(page)
        page.locator(".sentence-row").nth(4).locator(".sentence-detail").click()
        page.wait_for_selector(".details-drawer", timeout=5000)
        page.wait_for_timeout(350)
        check("details drawer opens", page.locator(".details-drawer").is_visible())
        check("drawer opening keeps page position", abs(scroll_y(page) - before) <= 3, (before, scroll_y(page)))
        check("drawer exposes seven layers", page.locator(".details-drawer").inner_text().find("七层") >= 0)
        shot(page, "04-desktop-details-drawer.png", full_page=False)
        page.keyboard.press("Escape")
        page.wait_for_timeout(350)
        check("Escape closes drawer", page.locator(".details-drawer").count() == 0)

        meta.locator("summary").click()
        page.wait_for_timeout(250)

        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(300)

        # --- follow highlight + container scroll -----------------------------
        loop = page.locator(".pc-loop input")
        if loop.is_checked():
            loop.click()
            page.wait_for_timeout(250)

        target_row = page.locator(".sentence-row").nth(11)
        target_row.scroll_into_view_if_needed()
        page.wait_for_timeout(250)
        before = scroll_y(page)
        target_row.locator(".sentence-seek").click()
        page.wait_for_timeout(800)
        check("row anchor click keeps page position", abs(scroll_y(page) - before) <= 3, (before, scroll_y(page)))
        check("row anchor seek lands", active_row(page) == cues[11]["id"], (active_row(page), cues[11]["id"]))

        if follow_text(page).endswith("关"):
            page.locator("[data-testid=follow-status]").click()
            page.wait_for_timeout(500)
        check("follow switch on", follow_text(page).endswith("开"), follow_text(page))

        first_index = row_index(page)
        first_scroll = list_scroll_top(page)
        page.wait_for_timeout(5600)
        second_index = row_index(page)
        second_scroll = list_scroll_top(page)
        check(
            "playback advances active sentence",
            second_index > first_index,
            (first_index, second_index),
        )
        check(
            "active sentence auto-scrolls its own container",
            second_scroll > first_scroll + 10,
            (first_scroll, second_scroll),
        )
        list_box = page.locator("[data-testid=sentence-list]").bounding_box()
        active_box = page.locator(".sentence-row.active").bounding_box()
        check(
            "followed row stays inside container",
            list_box is not None
            and active_box is not None
            and active_box["y"] >= list_box["y"] - 2
            and active_box["y"] + active_box["height"] <= list_box["y"] + list_box["height"] + 2,
            (list_box, active_box),
        )
        shot(page, "05-desktop-follow-active.png", full_page=False)

        page.locator(".pc-play").click()
        page.wait_for_timeout(250)
        page.locator("[data-testid=sentence-list]").hover()
        page.mouse.wheel(0, 280)
        page.wait_for_timeout(500)
        check("manual wheel pauses follow", follow_text(page).endswith("关"), follow_text(page))
        check(
            "follow checkbox mirrors paused state",
            page.locator("[data-testid=follow-toggle]").is_checked() is False,
        )
        page.locator("[data-testid=follow-status]").click()
        page.wait_for_timeout(300)
        check("follow can be resumed", follow_text(page).endswith("开"), follow_text(page))

        # --- full-text fold --------------------------------------------------
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(250)
        page.locator("[data-testid=transcript-full-toggle]").click()
        page.wait_for_timeout(450)
        check("full-text toggle shows full view", page.locator("[data-testid=sentence-full]").is_visible())
        check("sentence list hidden in full view", page.locator("[data-testid=sentence-list]").count() == 0)
        shot(page, "06-desktop-full-transcript.png")
        page.locator("[data-testid=transcript-full-toggle]").click()
        page.wait_for_timeout(350)
        check("sentence view restores", page.locator("[data-testid=sentence-list]").is_visible())

        # --- onboarding persists across reload / module switch --------------
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector(".study-page", timeout=45000)
        page.wait_for_timeout(1500)
        check(
            "onboarding does not repeat after reload",
            page.locator("[data-testid=onboarding-card]").count() == 0,
        )

        page.goto(f"{BASE}/#/reading", wait_until="domcontentloaded")
        page.wait_for_selector("[data-testid=reading-contract]", timeout=45000)
        page.wait_for_selector("[data-testid=onboarding-card]", timeout=15000)
        check(
            "reading gets its own onboarding",
            page.locator("[data-testid=onboarding-card]").get_attribute("data-module")
            == "reading",
        )
        check(
            "reading contract folded",
            page.locator("[data-testid=reading-contract]").evaluate("el => el.open") is False,
        )
        check(
            "reading details folded",
            page.locator("[data-testid=reading-details]").evaluate("el => el.open") is False,
        )
        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("reading has no horizontal overflow", overflow <= 1, overflow)
        shot(page, "07-reading-desktop.png")
        page.locator("[data-testid=onboarding-complete]").click()
        page.wait_for_selector("[data-testid=onboarding-card]", state="detached", timeout=15000)

        page.goto(f"{BASE}/#/speaking", wait_until="domcontentloaded")
        page.wait_for_selector("[data-testid=speaking-contract]", timeout=45000)
        page.wait_for_selector("[data-testid=onboarding-card]", timeout=15000)
        check(
            "speaking gets onboarding",
            page.locator("[data-testid=onboarding-card]").get_attribute("data-module")
            == "speaking",
        )
        check(
            "speaking contract folded",
            page.locator("[data-testid=speaking-contract]").evaluate("el => el.open") is False,
        )
        check(
            "speaking clip panel sticky",
            "study-sticky-panel" in (page.locator(".speaking-clip-panel").get_attribute("class") or ""),
        )
        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("speaking has no horizontal overflow", overflow <= 1, overflow)
        shot(page, "08-speaking-desktop.png")
        page.locator("[data-testid=onboarding-complete]").click()
        page.wait_for_selector("[data-testid=onboarding-card]", state="detached", timeout=15000)

        page.goto(f"{BASE}/#/writing", wait_until="domcontentloaded")
        page.wait_for_selector("[data-testid=writing-contract]", timeout=45000)
        page.wait_for_selector("[data-testid=onboarding-card]", timeout=15000)
        check(
            "writing gets onboarding",
            page.locator("[data-testid=onboarding-card]").get_attribute("data-module")
            == "writing",
        )
        check(
            "writing contract folded",
            page.locator("[data-testid=writing-contract]").evaluate("el => el.open") is False,
        )
        check(
            "writing task card sticky",
            "study-sticky-panel" in (page.locator("[data-testid=writing-task-card]").get_attribute("class") or ""),
        )
        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("writing has no horizontal overflow", overflow <= 1, overflow)
        shot(page, "09-writing-desktop.png")
        page.locator("[data-testid=onboarding-complete]").click()
        page.wait_for_selector("[data-testid=onboarding-card]", state="detached", timeout=15000)

        page.goto(f"{BASE}/#/listening", wait_until="domcontentloaded")
        page.wait_for_selector(".study-page", timeout=45000)
        page.wait_for_timeout(1500)
        check(
            "listening onboarding stays gone after round trip",
            page.locator("[data-testid=onboarding-card]").count() == 0,
        )

        state = get(
            "/api/v1/onboarding/state?"
            + urllib.parse.urlencode(
                {
                    "module_id": "listening",
                    "content_item_id": segment_id,
                    "anonymous_id": anon,
                }
            )
        )
        check(
            "server stores listening onboarding",
            state.get("status") == "completed",
            state,
        )
        report["onboarding_state"] = state

        page.locator("[data-testid=replay-onboarding]").click()
        page.wait_for_selector("[data-testid=onboarding-card]", timeout=5000)
        check(
            "replay reopens the guide",
            page.locator("[data-testid=onboarding-card]").get_attribute("data-module")
            == "listening",
        )
        shot(page, "10-desktop-onboarding-replay.png")
        page.locator("[data-testid=onboarding-skip]").click()
        page.wait_for_selector("[data-testid=onboarding-card]", state="detached", timeout=15000)
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector(".study-page", timeout=45000)
        page.wait_for_timeout(1200)
        check(
            "skip also persists",
            page.locator("[data-testid=onboarding-card]").count() == 0,
        )
        state = get(
            "/api/v1/onboarding/state?"
            + urllib.parse.urlencode(
                {
                    "module_id": "listening",
                    "content_item_id": segment_id,
                    "anonymous_id": anon,
                }
            )
        )
        check("server stores skip", state.get("status") == "skipped", state)
        report["onboarding_state_after_skip"] = state

        context.close()

        # --- mobile 390px ----------------------------------------------------
        mobile = browser.new_context(viewport={"width": 390, "height": 844})
        mobile_anon = str(uuid.uuid4())
        mobile.add_init_script(
            f"localStorage.setItem('langlab.anonymous_id', {json.dumps(mobile_anon)});"
        )
        mobile_page = mobile.new_page()
        mobile_page.on(
            "console",
            lambda message: ERRORS.append(f"mobile console: {message.text}")
            if message.type == "error"
            else None,
        )
        mobile_page.on("pageerror", lambda error: ERRORS.append(f"mobile pageerror: {error}"))
        mobile_page.goto(f"{BASE}/#/listening", wait_until="domcontentloaded")
        mobile_page.wait_for_selector("[data-testid=onboarding-card]", timeout=45000)
        mobile_page.wait_for_timeout(500)
        overflow = mobile_page.evaluate(
            "document.documentElement.scrollWidth - window.innerWidth"
        )
        check("mobile onboarding fits 390px", overflow <= 1, overflow)
        shot(mobile_page, "11-mobile-onboarding.png")
        mobile_page.locator("[data-testid=onboarding-complete]").click()
        mobile_page.wait_for_selector(
            "[data-testid=onboarding-card]", state="detached", timeout=15000
        )
        dismiss_preview(mobile_page)
        mobile_page.evaluate("window.scrollTo(0, 0)")
        mobile_page.wait_for_timeout(600)

        overflow = mobile_page.evaluate(
            "document.documentElement.scrollWidth - window.innerWidth"
        )
        check("mobile has no horizontal overflow", overflow <= 1, overflow)
        check(
            "mobile stage is not sticky",
            mobile_page.locator(".stage-sticky").evaluate(
                "el => getComputedStyle(el).position"
            )
            == "static",
        )
        mobile_subtitle = mobile_page.locator(".stage-subtitle").bounding_box()
        check(
            "mobile subtitle band bounded",
            mobile_subtitle is not None and mobile_subtitle["height"] <= 180,
            mobile_subtitle["height"] if mobile_subtitle else None,
        )
        shot(mobile_page, "12-mobile-top.png", full_page=False)

        mobile_page.locator(".sentence-row").nth(1).scroll_into_view_if_needed()
        mobile_page.wait_for_timeout(250)
        mobile_page.locator(".sentence-row").nth(1).locator(".sentence-seek").click()
        mobile_page.wait_for_timeout(700)
        check(
            "mobile sentence seek works",
            mobile_page.locator(".sentence-row.active").get_attribute("data-cue")
            == cues[1]["id"],
        )
        overflow = mobile_page.evaluate(
            "document.documentElement.scrollWidth - window.innerWidth"
        )
        check("mobile interaction keeps width", overflow <= 1, overflow)
        shot(mobile_page, "13-mobile-transcript.png", full_page=False)
        mobile.close()

        browser.close()

    check("no console errors", not ERRORS, ERRORS[:5])
    report["checks"] = CHECKS
    report["screenshots"] = SCREENSHOTS
    report["console_errors"] = ERRORS
    report["passed"] = True
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"all {len(CHECKS)} phase 2A checks passed")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001 - evidence must be written on failure too
        failed = {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "base_url": BASE,
            "api": API,
            "checks": CHECKS,
            "screenshots": SCREENSHOTS,
            "console_errors": ERRORS,
            "passed": False,
            "error": f"{type(error).__name__}: {error}",
        }
        REPORT.write_text(json.dumps(failed, ensure_ascii=False, indent=2), encoding="utf-8")
        raise
