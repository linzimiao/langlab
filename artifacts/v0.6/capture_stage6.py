"""Capture v0.6 stage 6 writing MVP evidence from the real API and seeded data.

Run with the API on :8000 and Vite on :5173:

    python3 artifacts/v0.6/capture_stage6.py

Exercises the full rules-only loop: pick a task, insert learned items from
reading/listening, write a mixed Chinese/English draft, inspect metrics and
1–2 actionable feedback items, accept feedback, revise, compare versions and
follow source jumps back to reading/listening/speaking. Also captures the
guidance research side panel and a 390 px mobile layout.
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
CHECKS: list[dict[str, object]] = []
ERRORS: list[str] = []

DRAFT_ONE = (
    "我们需要先理解客户的问题，然后再说明改进方案。我们要和销售教练一起练习。"
    "The sales process is slow, and the sales process needs courage. "
    "We need to commit to the task."
)
DRAFT_TWO = (
    "Nick is a B2B sales coach with over 30 years of experience, and he showed us how "
    "Fortune 500 companies keep their pipeline honest. Our team needs to improve the "
    "sales process because the current handoff is slow. I will commit to the task and "
    "ask for one concrete example before the next review."
)


def get(path: str):
    with urllib.request.urlopen(f"{API}{path}") as response:
        return json.load(response)


def check(name: str, condition: bool, detail: str = "") -> None:
    CHECKS.append({"name": name, "ok": bool(condition), "detail": detail})
    if not condition:
        raise AssertionError(f"{name}: {detail}")


def shot(page: Page, name: str, *, full_page: bool = False) -> None:
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(300)
    page.screenshot(path=str(OUT / name), full_page=full_page)
    print("saved", name)


def shot_at(page: Page, name: str, target: Locator) -> None:
    target.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=str(OUT / name))
    print("saved", name)


def goto(page: Page, route: str) -> None:
    page.goto(f"{BASE}/#{route}", wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(500)


def open_writing(page: Page) -> None:
    goto(page, "/writing")
    page.wait_for_selector("[data-testid=writing-task-card]", timeout=30000)
    page.wait_for_selector("[data-testid=writing-learned-item]", timeout=30000)
    page.wait_for_timeout(400)


def choose_task(page: Page, label: str) -> None:
    select = page.locator("[data-testid=writing-task-card] select").first
    select.select_option(label=label)
    page.wait_for_timeout(250)


def start_task(page: Page) -> None:
    button = page.get_by_role("button", name="开始这个任务")
    if button.count():
        button.click()
    page.wait_for_function(
        "() => { const area = document.querySelector('textarea.writing-textarea'); return area && !area.disabled; }",
        timeout=30000,
    )
    page.wait_for_timeout(600)


def insert_item(page: Page, module: str, needle: str) -> str:
    page.get_by_role("tab", name={"reading": "阅读", "listening": "听力", "speaking": "口语"}[module]).click()
    page.wait_for_function(
        "(module) => document.querySelectorAll(`.writing-item[data-module=${module}]`).length > 0",
        arg=module,
        timeout=30000,
    )
    candidates = page.locator(f".writing-item[data-module={module}]")
    item = candidates.filter(has_text=needle).first
    if item.count() == 0:
        item = candidates.first
    text = item.get_attribute("data-text") or ""
    item.get_by_role("button", name="插入草稿").click()
    page.wait_for_timeout(700)
    return text


def session_id(page: Page) -> str:
    value = page.evaluate("window.localStorage.getItem('langlab.writing.session')")
    check("writing session stored", bool(value), str(value))
    return str(value)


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
        page = context.new_page()
        page.on("pageerror", lambda error: ERRORS.append(f"desktop: {error}"))
        page.on("console", lambda message: ERRORS.append(f"console: {message.text}") if message.type == "error" else None)

        # 1. Studio and rule-generated catalog.
        open_writing(page)
        prompts = get("/api/v1/writing/prompts?limit=100")
        items = get("/api/v1/writing/items?limit=120")
        modules = {item["source_module"] for item in items["items"]}
        check("seeded prompts available", len(prompts) >= 9, str(len(prompts)))
        check("learned items cross modules", modules >= {"listening", "reading"}, str(modules))
        check("task card shows target items", page.locator("[data-testid=writing-targets]").count() == 1)
        shot(page, "stage6-01-writing-studio.png")

        generated = json.loads(
            urllib.request.urlopen(
                urllib.request.Request(
                    f"{API}/api/v1/writing/prompts/generate",
                    data=json.dumps(
                        {
                            "genre": "topic_response",
                            "difficulty": "short",
                            "goal": "说明一个观点并给出例子",
                            "interests": ["销售", "职业成长"],
                        }
                    ).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
            ).read()
        )
        check("rules generate a task", generated.get("source") == "rule", str(generated.get("source")))
        check(
            "generated task keeps Chinese instructions",
            bool(generated.get("instructions_zh")),
            str(generated.get("instructions_zh"))[:80],
        )
        check(
            "generated rubric disclaims grammar grading",
            "grammar_correctness" in (generated.get("rubric") or {}).get("not_graded", []),
            str(generated.get("rubric")),
        )

        # 2. Start the seeded work task, reuse learned items, write a mixed draft.
        choose_task(page, "工作场景 · 段落写作（销售流程问题）")
        start_task(page)
        inserted_reading = insert_item(page, "reading", "B2B sales coach")
        inserted_listening = insert_item(page, "listening", "B2B sales coach")
        shot_at(page, "stage6-02-learned-items.png", page.locator("[data-testid=writing-learned-items]"))

        editor = page.locator("textarea.writing-textarea")
        editor.fill(" ".join([DRAFT_ONE, inserted_reading, inserted_listening]))
        page.get_by_role("button", name="保存版本").click()
        page.wait_for_function(
            "() => document.querySelector('.writing-alert')?.textContent?.includes('已保存版本 1')",
            timeout=20000,
        )
        metric_text = page.locator(".writing-metric-card").all_inner_texts()
        check("six rule metrics rendered", len(metric_text) == 6, str(metric_text))
        check("native ratio metric visible", "母语占比" in " ".join(metric_text))
        check("target coverage metric visible", "目标覆盖" in " ".join(metric_text))

        page.get_by_role("button", name="评估并获取反馈").click()
        page.wait_for_selector(".writing-feedback-card", timeout=30000)
        cards = page.locator(".writing-feedback-card")
        check("one or two feedback items", 1 <= cards.count() <= 2, str(cards.count()))
        feedback_codes = [
            cards.nth(index).get_attribute("data-code") for index in range(cards.count())
        ]
        check("native ratio feedback present", "native_ratio_high" in feedback_codes, str(feedback_codes))
        shot_at(page, "stage6-03-metrics-feedback.png", page.locator("[data-testid=writing-metrics]"))

        # 3. Accept feedback, revise into English, evaluate again and compare versions.
        cards.first.get_by_role("button", name="采纳", exact=True).click()
        page.wait_for_function(
            "() => document.querySelectorAll('.writing-feedback-card.accepted').length >= 1",
            timeout=20000,
        )
        check("feedback accept is persisted", page.locator(".writing-feedback-card.accepted").count() >= 1)

        editor.fill(DRAFT_TWO)
        page.get_by_role("button", name="保存版本").click()
        page.wait_for_function(
            "() => document.querySelector('.writing-alert')?.textContent?.includes('已保存版本 2')",
            timeout=20000,
        )
        page.get_by_role("button", name="评估并获取反馈").click()
        page.wait_for_selector("[data-testid=writing-trend]", timeout=30000)
        page.wait_for_function(
            "() => document.querySelectorAll('.writing-trend svg').length >= 3",
            timeout=30000,
        )
        check("second revision recorded", page.locator(".writing-revision-list button").count() >= 2)
        check("trend appears after two attempts", page.locator(".writing-trend svg").count() >= 3)
        shot_at(page, "stage6-04-versions-trend.png", page.locator("[data-testid=writing-history]"))

        sid = session_id(page)
        panel = get(f"/api/v1/writing/sessions/{sid}")
        check("two immutable revisions", len(panel["revisions"]) >= 2, str(len(panel["revisions"])))
        check("attempts persisted", len(panel.get("attempts", [])) >= 2, str(len(panel.get("attempts", []))))
        check("item usage recorded", panel["usage"]["inserted_items"] >= 2, str(panel["usage"]))

        # 4. Source jumps back to reading, listening and speaking.
        page.get_by_role("tab", name="阅读").click()
        page.wait_for_timeout(700)
        reading_item = page.locator(".writing-item[data-module=reading]").first
        reading_text = reading_item.get_attribute("data-text") or ""
        reading_item.get_by_role("button", name="回看锚点").click()
        page.wait_for_selector("[data-testid=reading-selected-token]", timeout=30000)
        check("reading jump lands on a token", page.locator(".sr-token.active").count() >= 1)
        check("reading hash", page.evaluate("location.hash") == "#/reading", page.evaluate("location.hash"))
        chip_text = page.locator("[data-testid=reading-selected-token]").inner_text()
        check("reading selected chip", "锚点" in chip_text, chip_text)
        check(
            "reading token belongs to item",
            chip_text.split("·")[-1].strip().lower() in reading_text.lower(),
            f"{chip_text} / {reading_text}",
        )
        shot_at(page, "stage6-05-source-reading.png", page.locator("[data-testid=reading-selected-token]"))

        open_writing(page)
        page.get_by_role("tab", name="听力").click()
        page.wait_for_timeout(700)
        listening_item = page.locator(".writing-item[data-module=listening]").first
        listening_item.get_by_role("button", name="回看锚点").click()
        page.wait_for_selector(".align-row.active", timeout=30000)
        check("listening jump selects an anchor unit", page.locator(".align-row.active").count() >= 1)
        check("listening hash", page.evaluate("location.hash") == "#/listening", page.evaluate("location.hash"))
        shot(page, "stage6-06-source-listening.png")

        open_writing(page)
        page.get_by_role("tab", name="口语").click()
        page.wait_for_timeout(700)
        speaking_item = page.locator(".writing-item[data-module=speaking]").first
        speaking_text = speaking_item.get_attribute("data-text") or ""
        speaking_item.get_by_role("button", name="回看锚点").click()
        page.wait_for_selector(".unit-select select", timeout=30000)
        page.wait_for_timeout(1200)
        unit_value = page.locator(".unit-select select").input_value()
        check("speaking jump selects a unit", bool(unit_value), unit_value)
        check("speaking hash", page.evaluate("location.hash") == "#/speaking", page.evaluate("location.hash"))
        check(
            "speaking target text",
            speaking_text[:10].lower() in page.locator("body").inner_text().lower(),
            speaking_text,
        )
        shot(page, "stage6-07-source-speaking.png")

        # 5. Guidance deep research from a learned item.
        open_writing(page)
        research_item = page.locator(".writing-item").first
        research_text = research_item.get_attribute("data-text") or ""
        research_item.get_by_role("button", name="深度研究").click()
        page.wait_for_selector("[data-testid=guidance-tab-research]", timeout=30000)
        page.wait_for_timeout(600)
        sidebar = page.locator("[data-testid=guidance-sidebar]")
        check("research tab active", page.locator("[data-testid=guidance-tab-research]").count() == 1)
        check(
            "research shows sourced knowledge",
            page.locator("[data-testid=guidance-knowledge-card]").count() >= 1
            or "没有可靠的知识条目" in sidebar.inner_text(),
            sidebar.inner_text()[:120],
        )
        check("research sidebar visible", sidebar.count() == 1)
        shot(page, "stage6-08-deep-research.png")

        # 6. Persist evidence samples from the live DB and API.
        with psycopg.connect("postgresql:///langlab") as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT event_type, count(*) FROM writing.events
                    WHERE session_id = %s GROUP BY event_type ORDER BY event_type
                    """,
                    (sid,),
                )
                event_counts = {row[0]: row[1] for row in cursor.fetchall()}
        check("session events recorded", sum(event_counts.values()) >= 8, str(event_counts))
        check("source_jump events recorded", event_counts.get("source_jump", 0) >= 3, str(event_counts))
        (OUT / "stage6-events.json").write_text(
            json.dumps(
                {
                    "session_id": sid,
                    "anonymous_id": ANON,
                    "exported_at": datetime.now().isoformat(timespec="seconds"),
                    "event_counts": event_counts,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (OUT / "stage6-session.json").write_text(
            json.dumps(
                {
                    "session_id": sid,
                    "prompt": panel["prompt"],
                    "revisions": [
                        {
                            "version": revision["version"],
                            "word_count": revision["word_count"],
                            "diff": revision["diff"],
                            "metrics": revision["metrics"],
                        }
                        for revision in panel["revisions"]
                    ],
                    "attempts": panel.get("attempts", []),
                    "feedback": panel["feedback"],
                    "usage": panel["usage"],
                    "trend": panel["trend"],
                    "inserted_items": [inserted_reading, inserted_listening],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print("saved stage6-events.json / stage6-session.json")

        # 7. Mobile layout at 390 px.
        mobile = browser.new_context(
            viewport={"width": 390, "height": 844},
            is_mobile=True,
            has_touch=True,
            device_scale_factor=2,
        )
        mobile.add_init_script(
            "window.localStorage.setItem('langlab.anonymous_id', %s);" % json.dumps(ANON)
        )
        mobile_page = mobile.new_page()
        mobile_page.on("pageerror", lambda error: ERRORS.append(f"mobile: {error}"))
        open_writing(mobile_page)
        shot(mobile_page, "stage6-09-writing-mobile.png", full_page=False)
        mobile_page.locator("[data-testid=writing-learned-items]").scroll_into_view_if_needed()
        mobile_page.wait_for_timeout(350)
        mobile_page.screenshot(path=str(OUT / "stage6-10-writing-mobile-items.png"))
        print("saved stage6-10-writing-mobile-items.png")
        check(
            "mobile editor fits viewport",
            mobile_page.evaluate(
                "() => { const el = document.querySelector('[data-testid=writing-task-card]'); return !!el && el.getBoundingClientRect().width <= 390; }"
            ),
        )

        context.close()
        mobile.close()
        browser.close()

    check("no page errors", not ERRORS, " | ".join(ERRORS[:4]))
    (OUT / "stage6-checks.json").write_text(
        json.dumps(
            {
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "checks": CHECKS,
                "errors": ERRORS,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    passed = sum(1 for item in CHECKS if item["ok"])
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    print("saved stage6-checks.json")


if __name__ == "__main__":
    main()
