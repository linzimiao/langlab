"""Capture v0.5 stage 5 guidance evidence from the real API and seeded data.

Run with the API on :8000 and Vite on :5173:

    python3 artifacts/v0.5/capture_stage5.py

Exercises user questions, proactive hints and all four hint actions, anchor
explanations across listening/reading/speaking, the sourced knowledge card and
a 390 px mobile drawer. Screenshots, an event sample and a check report are
written next to this script.
"""

from __future__ import annotations

import json
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

import psycopg
from playwright.sync_api import Locator, Page, sync_playwright

API = "http://127.0.0.1:8000"
BASE = "http://127.0.0.1:5173"
OUT = Path(__file__).resolve().parent
ANON = str(uuid.uuid4())
HINT_CUE = 8
CHECKS: list[dict[str, object]] = []
ERRORS: list[str] = []


def get(path: str):
    with urllib.request.urlopen(f"{API}{path}") as response:
        return json.load(response)


def check(name: str, condition: bool, detail: str = "") -> None:
    CHECKS.append({"name": name, "ok": bool(condition), "detail": detail})
    if not condition:
        raise AssertionError(f"{name}: {detail}")


def shot(page: Page, name: str, *, full_page: bool = False) -> None:
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(350)
    page.screenshot(path=str(OUT / name), full_page=full_page)
    print("saved", name)


def shot_at(page: Page, name: str, target: Locator) -> None:
    target.scroll_into_view_if_needed()
    page.wait_for_timeout(350)
    page.screenshot(path=str(OUT / name))
    print("saved", name)


def attach_errors(page: Page, label: str) -> None:
    page.on("pageerror", lambda error: ERRORS.append(f"{label}: {error}"))


def goto(page: Page, module: str) -> None:
    page.goto(f"{BASE}/#{module}", wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(500)


def wait_panel(page: Page) -> None:
    page.wait_for_selector("[data-testid=guidance-sidebar]", timeout=20000)
    page.wait_for_selector("[data-testid=guidance-tab-map]", timeout=30000)
    page.wait_for_function(
        "() => !document.querySelector('.guidance-loading')",
        timeout=30000,
    )


def enter_listening(page: Page) -> None:
    mobile = (page.viewport_size or {}).get("width", 1440) <= 1180
    goto(page, "/listening")
    if mobile and page.locator(".guidance-close").count():
        page.locator(".guidance-close").click()
        page.wait_for_timeout(250)
    preview = page.get_by_role("button", name="看完了，开始精听")
    if preview.count():
        preview.click()
    page.wait_for_selector(".cue-row", timeout=20000)
    if mobile:
        page.locator("[data-testid=guidance-open]").click()
    wait_panel(page)


def trigger_hint(page: Page, cue_index: int = HINT_CUE) -> None:
    rows = page.locator(".cue-row")
    rows.nth(cue_index).click()
    page.wait_for_timeout(300)
    rows.nth(cue_index).click()
    page.wait_for_selector("[data-testid=guidance-hint]", timeout=20000)


def close_page(page: Page) -> None:
    page.close()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path="/usr/bin/chromium",
            args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required"],
        )
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        context.add_init_script(
            "window.localStorage.setItem('langlab.anonymous_id', %s);" % json.dumps(ANON)
        )

        # 1. Listening: map, ask, proactive hint + accept, language switch.
        page = context.new_page()
        attach_errors(page, "listening-main")
        enter_listening(page)
        sidebar = page.locator("[data-testid=guidance-sidebar]")
        check("listening sidebar embedded", sidebar.count() == 1)
        check("listening map loaded", page.locator("[data-testid=guidance-tab-map]").count() == 1)
        main_box = page.locator("main.page").bounding_box()
        rail_box = sidebar.bounding_box()
        check(
            "desktop rail does not overlap content",
            main_box is not None
            and rail_box is not None
            and rail_box["x"] >= main_box["x"] + main_box["width"] - 1,
            f"main={main_box} rail={rail_box}",
        )
        shot(page, "stage5-01-listening-map.png")

        page.locator("#guidance-question").fill("commitment 在这里怎么用？")
        sidebar.get_by_role("button", name="提问", exact=True).click()
        page.wait_for_selector("[data-testid=guidance-thread]", timeout=20000)
        thread = page.locator("[data-testid=guidance-thread]").inner_text()
        check("ask returns grounded answer", "第 9 句" in thread and "commitment" in thread.lower(), thread[:120])
        shot(page, "stage5-02-listening-ask.png")

        trigger_hint(page)
        hint = page.locator("[data-testid=guidance-hint]")
        check("proactive hint visible", hint.count() == 1)
        check("hint does not open a blocking dialog", page.locator("[role=dialog]").count() == 0)
        hint_text = hint.inner_text()
        check("replay hint copy", "重听" in hint_text, hint_text)
        for label in ("采纳", "稍后", "忽略", "不再提示"):
            check(f"hint action {label}", hint.get_by_role("button", name=label, exact=True).count() == 1)
        shot(page, "stage5-03-listening-hint.png")

        hint.get_by_role("button", name="采纳", exact=True).click()
        page.wait_for_function("() => !document.querySelector('[data-testid=guidance-hint]')", timeout=10000)
        page.wait_for_selector("[data-testid=guidance-tab-explain]", timeout=10000)
        check("accept opens explanation", page.locator("[data-testid=guidance-tab-explain]").count() == 1)
        shot(page, "stage5-04-listening-accepted.png")

        sidebar.get_by_role("button", name="EN", exact=True).click()
        page.wait_for_function(
            "() => document.querySelector('.guidance-head h3')?.textContent?.includes('What to practice now')",
            timeout=15000,
        )
        check("language switch renders English", "What to practice now" in sidebar.inner_text())
        shot(page, "stage5-05-listening-english.png")
        sidebar.get_by_role("button", name="中", exact=True).click()
        page.wait_for_function(
            "() => document.querySelector('.guidance-head h3')?.textContent?.includes('现在怎么练')",
            timeout=15000,
        )
        close_page(page)

        # 2. Hint ignore / later / dismiss each get a fresh session (cooldown-safe).
        for action, filename in (
            ("忽略", "stage5-06-listening-ignore.png"),
            ("稍后", None),
            ("不再提示", None),
        ):
            page = context.new_page()
            attach_errors(page, f"hint-{action}")
            enter_listening(page)
            trigger_hint(page)
            if filename:
                shot(page, filename)
            page.locator("[data-testid=guidance-hint]").get_by_role(
                "button", name=action, exact=True
            ).click()
            page.wait_for_function("() => !document.querySelector('[data-testid=guidance-hint]')", timeout=10000)
            page.wait_for_timeout(700)
            if action == "不再提示":
                # Replaying the same anchor must not resurface a dismissed hint.
                rows = page.locator(".cue-row")
                rows.nth(HINT_CUE).click()
                page.wait_for_timeout(300)
                rows.nth(HINT_CUE).click()
                page.wait_for_timeout(900)
                check(
                    "dismissed hint stays hidden",
                    page.locator("[data-testid=guidance-hint]").count() == 0,
                )
            close_page(page)

        # 3. Reading: inline anchor, explanation, sourced research card.
        page = context.new_page()
        attach_errors(page, "reading")
        goto(page, "/reading")
        page.wait_for_selector(".sr-token", timeout=20000)
        wait_panel(page)
        sidebar = page.locator("[data-testid=guidance-sidebar]")
        check("reading tokens rendered", page.locator(".sr-token").count() > 100)
        shot(page, "stage5-07-reading-embed.png")

        tokens = page.locator(".sr-token")
        token_index = next(
            index
            for index in range(tokens.count())
            if tokens.nth(index).inner_text().strip().lower() == "commitment"
        )
        tokens.nth(token_index).click()
        page.wait_for_selector("[data-testid=reading-selected-token]", timeout=10000)
        page.wait_for_selector("[data-testid=guidance-anchor]", timeout=10000)
        shot_at(page, "stage5-08-reading-anchor.png", page.locator("[data-testid=reading-selected-token]"))
        page.locator("[data-testid=guidance-anchor]").first.click()
        page.wait_for_selector("[data-testid=guidance-tab-explain]", timeout=15000)
        page.wait_for_function(
            "() => document.querySelector('[data-testid=guidance-tab-explain]')?.textContent?.toLowerCase().includes('commitment')",
            timeout=15000,
        )
        check(
            "reading anchor explanation",
            "commitment" in page.locator("[data-testid=guidance-tab-explain]").inner_text().lower(),
        )

        sidebar.get_by_role("tab", name="深度研究").click()
        card = page.locator('[data-testid=guidance-knowledge-card][data-term="commitment"]')
        card.wait_for(timeout=15000)
        card.get_by_role("button", name="词根词源", exact=True).click()
        page.wait_for_timeout(300)
        card_text = card.inner_text()
        check(
            "research card has sources",
            card.locator(".guidance-sources li").count() > 0 or "http" in card_text,
            card_text[:200],
        )
        check("research card has confidence", card.locator(".guidance-confidence").count() == 1)
        shot(page, "stage5-09-reading-research.png")
        card.get_by_role("button", name="有用", exact=True).click()
        page.wait_for_timeout(1200)
        close_page(page)

        # 4. Speaking: practice target anchor and explanation.
        page = context.new_page()
        attach_errors(page, "speaking")
        goto(page, "/speaking")
        page.wait_for_selector(".practice-anchor-row [data-testid=guidance-anchor]", timeout=30000)
        wait_panel(page)
        target_text = page.locator(".practice-text").inner_text().strip()
        check("speaking anchor button", page.locator(".practice-anchor-row [data-testid=guidance-anchor]").count() == 1)
        shot(page, "stage5-10-speaking-embed.png")
        page.locator(".practice-anchor-row [data-testid=guidance-anchor]").click()
        page.wait_for_selector("[data-testid=guidance-tab-explain]", timeout=15000)
        page.wait_for_timeout(500)
        speaking_explain = page.locator("[data-testid=guidance-tab-explain]").inner_text()
        check(
            "speaking explanation uses practice target",
            target_text[:24].lower() in speaking_explain.lower(),
            f"target={target_text[:60]} explain={speaking_explain[:120]}",
        )
        shot_at(page, "stage5-11-speaking-anchor.png", page.locator(".practice-anchor-row"))
        page.wait_for_timeout(700)
        close_page(page)

        # 5. Mobile: drawer, closed fab, hint card and accept.
        mobile = browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=2,
            is_mobile=True,
            has_touch=True,
        )
        mobile.add_init_script(
            "window.localStorage.setItem('langlab.anonymous_id', %s);" % json.dumps(ANON)
        )
        page = mobile.new_page()
        attach_errors(page, "mobile")
        enter_listening(page)
        check("mobile drawer open", page.locator("[data-testid=guidance-sidebar]").count() == 1)
        check("mobile backdrop", page.locator(".guidance-backdrop").count() == 1)
        check(
            "mobile no horizontal overflow",
            page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") == 0,
        )
        shot(page, "stage5-12-mobile-drawer.png")

        page.locator(".guidance-close").click()
        page.wait_for_selector("[data-testid=guidance-open]", timeout=10000)
        check("mobile closed shows fab", page.locator("[data-testid=guidance-open]").count() == 1)
        shot(page, "stage5-13-mobile-closed.png")

        rows = page.locator(".cue-row")
        rows.nth(HINT_CUE).click()
        page.wait_for_timeout(300)
        rows.nth(HINT_CUE).click()
        page.wait_for_selector(".guidance-fab-dot", timeout=15000)
        page.locator("[data-testid=guidance-open]").click()
        page.wait_for_selector("[data-testid=guidance-hint]", timeout=10000)
        for label in ("采纳", "稍后", "忽略", "不再提示"):
            check(
                f"mobile hint action {label}",
                page.locator("[data-testid=guidance-hint]").get_by_role(
                    "button", name=label, exact=True
                ).is_visible(),
            )
        shot(page, "stage5-14-mobile-hint.png")
        page.locator("[data-testid=guidance-hint]").get_by_role(
            "button", name="采纳", exact=True
        ).click()
        page.wait_for_function("() => !document.querySelector('[data-testid=guidance-hint]')", timeout=10000)
        shot(page, "stage5-15-mobile-accepted.png")
        page.wait_for_timeout(700)
        close_page(page)
        mobile.close()
        context.close()
        browser.close()

    check("no page errors", not ERRORS, "; ".join(ERRORS[:5]))

    # 6. Event, hint, feedback and session samples from the real database.
    with psycopg.connect("postgresql:///langlab", row_factory=psycopg.rows.dict_row) as connection:
        sessions = connection.execute(
            """
            SELECT id, module_id, content_item_id, language, hints_enabled, status,
                   context_hash, context, created_at, last_active_at
            FROM guidance.sessions
            WHERE anonymous_id = %s
            ORDER BY created_at
            """,
            (ANON,),
        ).fetchall()
        events = connection.execute(
            """
            SELECT id, session_id, client_event_id, event_type, module_id, content_item_id,
                   annotation_id, trigger, knowledge_entry_id, confidence, payload, created_at
            FROM guidance.events
            WHERE anonymous_id = %s
            ORDER BY created_at
            """,
            (ANON,),
        ).fetchall()
        hints = connection.execute(
            """
            SELECT h.id, h.session_id, h.kind, h.trigger, h.status, h.dedupe_key,
                   h.knowledge_entry_id, h.created_at, h.responded_at
            FROM guidance.hints h
            JOIN guidance.sessions s ON s.id = h.session_id
            WHERE s.anonymous_id = %s
            ORDER BY h.created_at
            """,
            (ANON,),
        ).fetchall()
        feedback = connection.execute(
            """
            SELECT f.id, f.session_id, f.message_id, f.hint_id, f.knowledge_entry_id,
                   f.rating, f.reason, f.created_at
            FROM guidance.feedback f
            JOIN guidance.sessions s ON s.id = f.session_id
            WHERE s.anonymous_id = %s
            ORDER BY f.created_at
            """,
            (ANON,),
        ).fetchall()

    statuses = {row["status"] for row in hints}
    for expected in ("accepted", "ignored", "later", "dismissed"):
        check(f"hint status {expected}", expected in statuses, str(sorted(statuses)))
    event_types = {row["event_type"] for row in events}
    for expected in ("anchor_open", "ask_submit", "hint_shown", "hint_action", "feedback", "language_switch", "tab_view"):
        check(f"event {expected}", expected in event_types, str(sorted(event_types)))
    check("feedback persisted", len(feedback) >= 1, str(len(feedback)))
    check("session snapshots persisted", len(sessions) >= 6, str(len(sessions)))
    telemetry_complete = all(
        row["module_id"] == "guidance" and row["content_item_id"] and row["trigger"]
        for row in events
    )
    check("event telemetry core fields", telemetry_complete)
    proactive_events = [row for row in events if row["trigger"] == "proactive"]
    check("proactive events present", len(proactive_events) >= 4, str(len(proactive_events)))
    check(
        "proactive events carry knowledge confidence",
        all(row["knowledge_entry_id"] and row["confidence"] for row in proactive_events),
        str([(row["event_type"], row["confidence"]) for row in proactive_events]),
    )

    knowledge = get("/api/v1/guidance/knowledge?limit=100")
    sample = next(item for item in knowledge["items"] if item["term"] == "commitment")
    uncertain = next(item for item in knowledge["items"] if item["confidence"] == "uncertain")

    dump = lambda value: json.loads(json.dumps(value, ensure_ascii=False, default=str))
    (OUT / "stage5-events.json").write_text(
        json.dumps(
            dump(
                {
                    "anonymous_id": ANON,
                    "captured_at": datetime.now().astimezone().isoformat(),
                    "sessions": sessions,
                    "events": events,
                    "hints": hints,
                    "feedback": feedback,
                }
            ),
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (OUT / "stage5-knowledge-sample.json").write_text(
        json.dumps(dump({"commitment": sample, "uncertain": uncertain}), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (OUT / "stage5-playwright-report.json").write_text(
        json.dumps(
            {
                "anonymous_id": ANON,
                "checks": CHECKS,
                "errors": ERRORS,
                "counts": {
                    "sessions": len(sessions),
                    "events": len(events),
                    "hints": len(hints),
                    "feedback": len(feedback),
                    "knowledge": knowledge["total"],
                },
                "screenshots": sorted(path.name for path in OUT.glob("stage5-*.png")),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(
        "captured",
        len(CHECKS),
        "checks;",
        len(events),
        "events;",
        len(hints),
        "hints;",
        len(feedback),
        "feedback",
    )


if __name__ == "__main__":
    main()
