#!/usr/bin/env python3
"""Phase 2B verification: inline pronunciation, contextual hints and design tokens.

Runs against the isolated worktree servers:
  API  http://127.0.0.1:8012
  Web  http://127.0.0.1:5176
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = "http://127.0.0.1:5176"
HERE = Path(__file__).resolve().parent
SHOTS = HERE / "screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)

RESULTS: list[dict[str, object]] = []
FAILURES: list[str] = []


def check(name: str, ok: bool, detail: object = "") -> bool:
    RESULTS.append({"name": name, "ok": bool(ok), "detail": detail})
    print(f"{'PASS' if ok else 'FAIL'} · {name} · {detail}")
    if not ok:
        FAILURES.append(name)
    return bool(ok)


def shot(page: Page, name: str) -> None:
    page.screenshot(path=str(SHOTS / name), full_page=False)
    print(f"SHOT · {SHOTS / name}")


def parse_rgb(value: str) -> tuple[float, float, float]:
    numbers = [float(item) for item in re.findall(r"[\d.]+", value)[:3]]
    return (numbers[0], numbers[1], numbers[2])


def luminance(rgb: tuple[float, float, float]) -> float:
    channels = []
    for item in rgb:
        value = item / 255
        channels.append(value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(fg: str, bg: str) -> float:
    first, second = luminance(parse_rgb(fg)), luminance(parse_rgb(bg))
    high, low = max(first, second), min(first, second)
    return round((high + 0.05) / (low + 0.05), 2)


def style(page: Page, selector: str, prop: str) -> str:
    return page.eval_on_selector(selector, f"el => getComputedStyle(el).{prop}")


def start_from_preview(page: Page) -> None:
    button = page.get_by_role("button", name="看完了，开始精听")
    if button.count() > 0 and button.is_visible():
        button.click()
    page.wait_for_selector(".stage-toolbar", timeout=15_000)


def collect_hint_keys(page: Page) -> list[str]:
    cards = page.locator("[data-testid=hint-card]")
    return [cards.nth(i).get_attribute("data-hint-key") for i in range(cards.count())]


def main() -> int:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path="/usr/bin/chromium",
            headless=True,
            args=["--no-sandbox"],
        )

        # ---------------------------------------------------------------- desktop
        desktop = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        page = desktop.new_page()
        page_errors: list[str] = []
        console_errors: list[str] = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)

        page.goto(BASE, wait_until="domcontentloaded")
        page.wait_for_selector(".preview-gate", timeout=20_000)
        quiz = page.evaluate(
            """async () => {
                const segments = await (await fetch('/api/v1/listening/segments')).json();
                const preview = await (await fetch(`/api/v1/listening/segments/${segments[0].id}/preview`)).json();
                return { segmentId: segments[0].id, quiz: preview.quiz.map(q => ({
                    answer: q.answer_index, options: (q.options || []).length
                })) };
            }"""
        )
        page.get_by_role("button", name="小测").click()
        cards = page.locator(".quiz-card")
        for index, question in enumerate(quiz["quiz"]):
            pick = (question["answer"] + 1) % question["options"]
            cards.nth(index).locator(".quiz-option").nth(pick).click()

        start_from_preview(page)
        page.wait_for_selector("[data-testid=hint-panel]", timeout=8_000)
        first_keys = collect_hint_keys(page)
        check("low-score hint is raised from preview quiz", "low_quiz_score" in first_keys, first_keys)
        check("first visit hint is raised", "first_visit" in first_keys, first_keys)
        check("hint drawer shows 1–3 cards", 1 <= len(first_keys) <= 3, len(first_keys))
        check(
            "every hint card has an executable action",
            page.locator("[data-testid=hint-card] [data-testid=hint-action]").count() == len(first_keys),
            len(first_keys),
        )
        check(
            "hint card has an expandable why",
            page.locator(".hint-why summary").count() == len(first_keys),
            page.locator(".hint-why summary").count(),
        )
        shot(page, "01-desktop-hint-first-visit-low-score.png")

        page.locator(".hint-why summary").first.click()
        check(
            "why details expands on click",
            page.locator(".hint-why").first.evaluate("el => el.open === true"),
        )
        shot(page, "02-desktop-hint-why.png")
        page.locator("[data-testid=hint-close]").click()
        check("hint drawer closes", page.locator("[data-testid=hint-panel]").count() == 0)
        check(
            "seen hints no longer badge the FAB",
            page.locator("[data-testid=hint-fab] .hint-count").count() == 0,
        )

        # Inline pronunciation: pick a sentence that also has chunk-level matches.
        toggles = page.locator("[data-testid=sentence-pron-toggle]")
        check("sentence rows expose a pronunciation toggle", toggles.count() > 0, toggles.count())
        chosen = -1
        for index in range(min(toggles.count(), 8)):
            toggles.nth(index).click()
            if page.locator("[data-testid=chunk-pron-row]").count() > 0:
                chosen = index
                break
            toggles.nth(index).click()
        check("expanded sentence shows chunk-level pronunciation rows", chosen >= 0, chosen)

        inline = page.eval_on_selector_all(
            "[data-testid=sentence-pron-inline] [data-phenomenon-id]",
            "els => els.map(e => ({id: e.dataset.phenomenonId, standard: e.dataset.standard, spoken: e.dataset.spoken}))",
        )
        chunks = page.eval_on_selector_all(
            "[data-testid=chunk-pron-inline] [data-phenomenon-id]",
            "els => els.map(e => ({id: e.dataset.phenomenonId, standard: e.dataset.standard, spoken: e.dataset.spoken}))",
        )
        check("sentence inline shows oral and standard forms", len(inline) > 0 and all(item["spoken"] is not None for item in inline), inline[:2])
        inline_pairs = {(item["id"], item["standard"], item["spoken"]) for item in inline}
        check(
            "chunk forms reuse the same sentence data",
            len(chunks) > 0 and all((item["id"], item["standard"], item["spoken"]) in inline_pairs for item in chunks),
            chunks[:2],
        )
        page.locator("[data-testid=sentence-pron-panel]").scroll_into_view_if_needed()
        shot(page, "03-desktop-pronunciation-inline.png")

        # Compare with the independent pronunciation phenomenon list.
        page.locator(".level-tab", has_text="发音现象").click()
        page.wait_for_timeout(350)
        independent = page.eval_on_selector_all(
            ".alignment-list [data-phenomenon-id]",
            "els => els.map(e => ({id: e.dataset.phenomenonId, standard: e.dataset.standard, spoken: e.dataset.spoken}))",
        )
        independent_map = {item["id"]: item for item in independent}
        missing = [item for item in inline if item["id"] not in independent_map]
        mismatched = [
            item
            for item in inline
            if item["id"] in independent_map
            and (independent_map[item["id"]]["standard"] != item["standard"]
                 or independent_map[item["id"]]["spoken"] != item["spoken"])
        ]
        check("independent phenomenon list exposes all inline anchors", len(missing) == 0, len(independent))
        check("inline and independent lists agree on forms", len(mismatched) == 0, mismatched[:2])
        page.locator(".alignment-panel").scroll_into_view_if_needed()
        shot(page, "04-desktop-phenomenon-list.png")

        # Replay hint after three clicks on the same anchor.
        rows = page.locator(".sentence-row")
        target_row = rows.first
        target_row.scroll_into_view_if_needed()
        for _ in range(3):
            target_row.locator(".sentence-seek").click()
            page.wait_for_timeout(180)
        fab_badge = page.locator("[data-testid=hint-fab] .hint-count")
        check("replay badge appears after three replays", fab_badge.count() == 1, fab_badge.inner_text() if fab_badge.count() else "0")
        page.locator("[data-testid=hint-fab]").click()
        replay_keys = collect_hint_keys(page)
        check("replay hint names the repeated anchor", "replay_three_times" in replay_keys, replay_keys)
        shot(page, "05-desktop-replay-hint.png")

        # Token values and contrast while a hint card is visible.
        token_values = page.evaluate(
            """() => {
                const root = getComputedStyle(document.documentElement);
                return {
                    tap: root.getPropertyValue('--tap-min').trim(),
                    space1: root.getPropertyValue('--space-1').trim(),
                    space2: root.getPropertyValue('--space-2').trim(),
                    radiusPill: root.getPropertyValue('--radius-pill').trim(),
                    textXs: root.getPropertyValue('--text-xs').trim(),
                    textMuted: root.getPropertyValue('--text-muted').trim(),
                    textFaint: root.getPropertyValue('--text-faint').trim(),
                    durFast: root.getPropertyValue('--dur-fast').trim(),
                    sentencePadding: getComputedStyle(document.querySelector('.sentence-module')).padding,
                    toolbarGap: getComputedStyle(document.querySelector('.stage-toolbar')).gap,
                };
            }"""
        )
        check("token · 44px tap target", token_values["tap"] == "44px", token_values["tap"])
        check("token · 8pt spacing", token_values["space1"] == "8px" and token_values["space2"] == "16px", token_values)
        check("token · type scale and motion", token_values["textXs"] == "0.75rem" and token_values["durFast"] == "140ms", token_values)
        check("tokens applied to listening panels", token_values["sentencePadding"] == "16px" and token_values["toolbarGap"] == "16px", token_values)

        card_color = style(page, ".hint-card p", "color")
        card_bg = style(page, ".hint-card", "backgroundColor")
        signal_color = style(page, ".hint-signal", "color")
        foot_color = style(page, ".sentence-foot", "color")
        module_bg = style(page, ".sentence-module", "backgroundColor")
        check("contrast · hint body ≥ 4.5", contrast(card_color, card_bg) >= 4.5, f"{contrast(card_color, card_bg)} ({card_color} on {card_bg})")
        check("contrast · hint label ≥ 4.5", contrast(signal_color, card_bg) >= 4.5, f"{contrast(signal_color, card_bg)} ({signal_color})")
        check("contrast · sentence footnote ≥ 4.5", contrast(foot_color, module_bg) >= 4.5, f"{contrast(foot_color, module_bg)} ({foot_color})")
        page.locator("[data-testid=hint-close]").click()

        # Cooldown: re-open immediately and expect no repeated card.
        page.locator("[data-testid=hint-fab]").click()
        check("seen replay hint is not repeated inside cooldown", page.locator("[data-testid=hint-empty]").count() == 1, collect_hint_keys(page))
        page.locator("[data-testid=hint-tab-practice]").click()
        practice_actions = page.locator("[data-testid=hint-practice-action]")
        check("怎么练 keeps exactly three short cards", practice_actions.count() == 3, practice_actions.count())
        shot(page, "06-desktop-practice-cards.png")
        page.locator("[data-testid=hint-close]").click()

        # Stalled hint after a quiet pause.
        play = page.locator(".pc-play")
        if play.get_attribute("aria-label") == "暂停":
            play.click()
        page.wait_for_timeout(48_000)
        stalled_badge = page.locator("[data-testid=hint-fab] .hint-count")
        check("stalled badge appears after 45s of inactivity", stalled_badge.count() == 1, stalled_badge.inner_text() if stalled_badge.count() else "0")
        page.locator("[data-testid=hint-fab]").click()
        stalled_keys = collect_hint_keys(page)
        check("stalled hint suggests continuing", "stalled_45s" in stalled_keys, stalled_keys)
        shot(page, "07-desktop-stalled-hint.png")
        page.locator("[data-testid=hint-close]").click()

        # Durable state reaches the API.
        page.wait_for_timeout(600)
        anonymous = page.evaluate("localStorage.getItem('langlab.anonymous_id')")
        stored_states = page.evaluate(
            """async ({anonymous, segmentId}) => {
                const query = new URLSearchParams({
                    module_id: 'listening', content_item_id: segmentId, anonymous_id: anonymous,
                });
                return (await (await fetch(`/api/v1/hints/state?${query}`)).json()).items;
            }""",
            {"anonymous": anonymous, "segmentId": quiz["segmentId"]},
        )
        stored_map = {item["hint_key"]: item for item in stored_states}
        check(
            "hint states persist through the API",
            {"first_visit", "low_quiz_score", "replay_three_times"} <= set(stored_map),
            sorted(stored_map),
        )
        check(
            "seen hints carry a cooldown",
            stored_map.get("first_visit", {}).get("cooldown_until") is not None,
            stored_map.get("first_visit", {}).get("cooldown_until"),
        )

        check("no uncaught page errors on desktop", len(page_errors) == 0, page_errors[:2])

        # ------------------------------------------------------------------ error
        error_context = browser.new_context(viewport={"width": 1440, "height": 900})
        error_page = error_context.new_page()
        error_page.route("**/media/**", lambda route: route.abort())
        error_page.goto(BASE, wait_until="domcontentloaded")
        error_page.wait_for_selector(".preview-gate", timeout=20_000)
        start_from_preview(error_page)
        error_page.wait_for_selector("[data-testid=hint-panel]", timeout=8_000)
        error_keys = collect_hint_keys(error_page)
        check("media error raises the error hint", "media_error" in error_keys, error_keys)
        shot(error_page, "08-desktop-error-hint.png")
        error_page.locator("[data-testid=hint-close]").click()
        error_context.close()

        # ----------------------------------------------------------------- mobile
        mobile = browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=1,
            has_touch=True,
            locale="zh-CN",
        )
        mobile_page = mobile.new_page()
        mobile_errors: list[str] = []
        mobile_page.on("pageerror", lambda error: mobile_errors.append(str(error)))
        mobile_page.goto(BASE, wait_until="domcontentloaded")
        mobile_page.wait_for_selector(".preview-gate", timeout=20_000)
        start_from_preview(mobile_page)
        mobile_page.wait_for_selector("[data-testid=hint-panel]", timeout=8_000)
        shot(mobile_page, "09-mobile-hint-panel.png")

        panel_box = mobile_page.locator("[data-testid=hint-panel]").bounding_box()
        check("mobile · hint drawer fits 390px", panel_box is not None and panel_box["width"] <= 390 and panel_box["x"] >= 0, panel_box)
        fab_box = mobile_page.locator("[data-testid=hint-fab]").bounding_box()
        check("mobile · hint FAB is a 44px target", fab_box is not None and fab_box["height"] >= 44, fab_box)
        action_box = mobile_page.locator("[data-testid=hint-action]").first.bounding_box()
        check("mobile · hint action is a 44px target", action_box is not None and action_box["height"] >= 44, action_box)

        tap_boxes = mobile_page.evaluate(
            """() => {
                const selectors = [
                    '.stage-toolbar .btn-small',
                    '.stage-toolbar .follow-status',
                    '.sentence-seek',
                    '.sentence-detail',
                    '.mode-btn',
                    '[data-testid=hint-fab]',
                ];
                const rows = [];
                for (const selector of selectors) {
                    const element = document.querySelector(selector);
                    if (!element) continue;
                    const rect = element.getBoundingClientRect();
                    rows.push({selector, height: Math.round(rect.height), width: Math.round(rect.width)});
                }
                return rows;
            }"""
        )
        check("mobile · key listening controls keep ≥44px height", all(row["height"] >= 44 for row in tap_boxes), tap_boxes)
        check(
            "mobile · no horizontal overflow",
            mobile_page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"),
            mobile_page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"),
        )
        check(
            "mobile · stage is intentionally not sticky",
            mobile_page.eval_on_selector(".stage-sticky", "el => getComputedStyle(el).position") == "static",
        )

        mobile_page.locator("[data-testid=hint-close]").click()
        mobile_toggle = mobile_page.locator("[data-testid=sentence-pron-toggle]").first
        check("mobile · sentence pronunciation toggle exists", mobile_toggle.count() == 1)
        mobile_toggle.click(force=True)
        mobile_page.wait_for_selector("[data-testid=sentence-pron-panel]")
        mobile_panel_box = mobile_page.locator("[data-testid=sentence-pron-panel]").bounding_box()
        check(
            "mobile · pronunciation panel stays inside viewport",
            mobile_panel_box is not None
            and mobile_panel_box["x"] >= 0
            and mobile_panel_box["x"] + mobile_panel_box["width"] <= 390,
            mobile_panel_box,
        )
        shot(mobile_page, "10-mobile-pronunciation.png")
        check("no uncaught page errors on mobile", len(mobile_errors) == 0, mobile_errors[:2])

        desktop.close()
        mobile.close()
        browser.close()

    summary = {
        "checks": RESULTS,
        "passed": sum(1 for item in RESULTS if item["ok"]),
        "failed": len(FAILURES),
        "failures": FAILURES,
    }
    (HERE / "verification.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\n{summary['passed']}/{len(RESULTS)} checks passed")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
