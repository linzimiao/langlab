"""Capture v0.7 stage 7 language-foundation evidence from the real API and packs.

Run with the API on :8000 and Vite on :5173:

    python3 artifacts/v0.7/capture_stage7.py

Covers: zh default, English UI, Japanese stub fallback, multi-base/multi-target
repertoire, explanation-language switch, content-language filtering on the
reading page, guidance language following the global explanation language,
missing-key fallback/recording, and a 390 px mobile layout.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

import psycopg
from playwright.sync_api import Page, sync_playwright

API = "http://127.0.0.1:8000"
BASE = "http://127.0.0.1:5173"
OUT = Path(__file__).resolve().parent
ANON = str(uuid.uuid4())
CHECKS: list[dict[str, object]] = []
ERRORS: list[str] = []


def get(path: str):
    with urllib.request.urlopen(f"{API}{path}") as response:
        return json.load(response)


def settings() -> dict:
    query = urllib.parse.urlencode({"anonymous_id": ANON})
    return get(f"/api/v1/language/settings?{query}")


def check(name: str, condition: bool, detail: str = "") -> None:
    CHECKS.append({"name": name, "ok": bool(condition), "detail": detail})
    if not condition:
        raise AssertionError(f"{name}: {detail}")


def shot(page: Page, name: str, *, full_page: bool = False) -> None:
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(300)
    page.screenshot(path=str(OUT / name), full_page=full_page)
    print("saved", name)


def shot_at(page: Page, name: str, selector: str) -> None:
    target = page.locator(selector).first
    target.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=str(OUT / name))
    print("saved", name)


def goto(page: Page, route: str) -> None:
    page.goto(f"{BASE}/#{route}", wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(400)


def open_language(page: Page, expected_title: str) -> None:
    goto(page, "/language")
    page.wait_for_selector("[data-testid=language-settings-page]", timeout=30000)
    page.wait_for_function(
        "(title) => document.querySelector('.language-page h1')?.textContent?.trim() === title",
        arg=expected_title,
        timeout=30000,
    )
    page.wait_for_timeout(300)


def wait_title(page: Page, expected: str) -> None:
    page.wait_for_function(
        "(title) => document.querySelector('.language-page h1')?.textContent?.trim() === title",
        arg=expected,
        timeout=30000,
    )
    page.wait_for_timeout(250)


def save(page: Page) -> None:
    page.get_by_test_id("language-save").click()
    page.wait_for_selector(".lang-alert.info", timeout=30000)
    page.wait_for_function(
        "() => !document.querySelector('[data-testid=language-save]')?.disabled",
        timeout=30000,
    )
    page.wait_for_timeout(400)


def db_state() -> dict:
    result: dict[str, object] = {}
    with psycopg.connect("postgresql:///langlab") as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT event_type, count(*) FROM language.events "
                "WHERE owner_key = %s GROUP BY event_type ORDER BY event_type",
                (f"anonymous:{ANON}",),
            )
            result["events"] = {row[0]: row[1] for row in cursor.fetchall()}
            cursor.execute(
                "SELECT role, language, proficiency, is_primary "
                "FROM language.learner_languages WHERE anonymous_id = %s "
                "ORDER BY role, language",
                (ANON,),
            )
            result["learners"] = [
                {
                    "role": row[0],
                    "language": row[1],
                    "proficiency": row[2],
                    "primary": row[3],
                }
                for row in cursor.fetchall()
            ]
            cursor.execute(
                "SELECT ui_language, base_language, target_language, "
                "explanation_language, content_language "
                "FROM language.settings WHERE anonymous_id = %s",
                (ANON,),
            )
            row = cursor.fetchone()
            result["settings"] = (
                {
                    "ui": row[0],
                    "base": row[1],
                    "target": row[2],
                    "explanation": row[3],
                    "content": row[4],
                }
                if row
                else None
            )
            cursor.execute(
                "SELECT language, count(*) FROM language.events "
                "WHERE owner_key = %s AND event_type = 'missing_key' "
                "GROUP BY language ORDER BY language",
                (f"anonymous:{ANON}",),
            )
            result["missing_by_language"] = {row[0]: row[1] for row in cursor.fetchall()}
    return result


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
        page.on("console", lambda message: ERRORS.append(message.text) if message.type == "error" else None)
        page.on("pageerror", lambda error: ERRORS.append(str(error)))

        # 1. Default zh + complete pack registry.
        open_language(page, "语言设置")
        default = settings()
        check("default ui zh", default["ui_language"] == "zh", str(default["ui_language"]))
        check("default base zh", default["base_language"] == "zh", str(default["base_language"]))
        check("default target en", default["target_language"] == "en", str(default["target_language"]))
        check("default content en", default["content_language"] == "en", str(default["content_language"]))
        registry = get("/api/v1/language/registry")
        statuses = {entry["code"]: entry["status"] for entry in registry["languages"]}
        check("three packs registered", len(registry["languages"]) == 3, str(statuses))
        check("en/zh active", statuses.get("en") == "active" and statuses.get("zh") == "active", str(statuses))
        check("ja stub", statuses.get("ja") == "stub", str(statuses))
        check("eight capabilities", len(registry["capabilities"]) == 8, str(registry["capabilities"]))
        check("zh pack card", page.locator("[data-testid=pack-zh]").count() == 1)
        check("ja stub badge", "stub" in page.locator("[data-testid=pack-ja]").inner_text().lower())
        check("fallback zh is exact", "zh" in page.locator("[data-testid=language-fallback]").inner_text())
        shot(page, "stage7-01-language-zh.png", full_page=True)

        # 2. Missing key: fallback copy renders and the event is recorded.
        page.wait_for_function(
            "() => document.querySelector('[data-testid=language-missing-demo]')"
            "?.textContent?.includes('1 个缺失 key')",
            timeout=30000,
        )
        demo = page.get_by_test_id("language-missing-demo").inner_text()
        check("missing key shows fallback", "缺 key 回退" in demo, demo)
        check("missing key recorded in UI", "1 个缺失 key" in demo, demo)
        page.wait_for_timeout(500)
        events = db_state()["events"]
        check("missing_key event stored", events.get("missing_key", 0) >= 1, str(events))

        # 3. Switch UI to English and verify shell + page copy.
        page.get_by_test_id("quick-ui-en").click()
        wait_title(page, "Language settings")
        check(
            "nav switches to English",
            "Listening" in page.locator(".domain-nav").inner_text(),
        )
        check("settings ui en", settings()["ui_language"] == "en")
        shot(page, "stage7-02-ui-en.png", full_page=True)

        # 4. Switch UI to the Japanese stub; missing copy falls back to zh.
        page.get_by_test_id("quick-ui-ja").click()
        wait_title(page, "言語設定")
        body = page.locator(".language-page").inner_text()
        check("ja stub title localized", "言語設定" in body)
        check("ja stub subtitle falls back to zh", "选择界面根基语言" in body, body[:300])
        stats = page.locator("[data-testid=language-fallback] .lang-stats").inner_text()
        chain = page.locator("[data-testid=language-fallback] .lang-chain").inner_text()
        check("ja chain includes zh fallback", "ja" in chain and "zh" in chain, chain)
        zh_keys = next(entry["ui_key_count"] for entry in registry["languages"] if entry["code"] == "zh")
        ja_keys = next(entry["ui_key_count"] for entry in registry["languages"] if entry["code"] == "ja")
        check("ja fallback count", str(zh_keys - ja_keys) in stats, stats)
        check("settings ui ja", settings()["ui_language"] == "ja")
        shot(page, "stage7-03-ui-ja-stub.png", full_page=True)

        # 5. Back to zh, add a second base and target, set explanation English.
        page.get_by_test_id("quick-ui-zh").click()
        wait_title(page, "语言设置")
        base_row = page.locator("[data-testid=base-repertoire] .lang-row[data-language=en]")
        base_row.locator("input[type=checkbox]").check()
        base_row.locator("select").select_option("advanced")
        target_row = page.locator("[data-testid=target-repertoire] .lang-row[data-language=ja]")
        target_row.locator("input[type=checkbox]").check()
        page.get_by_test_id("language-explanation-select").select_option("en")
        save(page)
        current = settings()
        check("two base languages", len(current["base_languages"]) == 2, str(current["base_languages"]))
        check("two target languages", len(current["target_languages"]) == 2, str(current["target_languages"]))
        check(
            "advanced base proficiency",
            any(
                item["language"] == "en" and item["proficiency"] == "advanced"
                for item in current["base_languages"]
            ),
            str(current["base_languages"]),
        )
        check("explanation en persisted", current["explanation_language"] == "en")
        shot_at(page, "stage7-04-multi-base.png", ".lang-settings-panel")

        # 6. Content preview follows the content language: en has rows, zh is empty.
        en_preview = page.get_by_test_id("language-content-preview").inner_text()
        check("en content preview has counts", "302" in en_preview or "material" in en_preview, en_preview)
        page.get_by_test_id("quick-content-zh").click()
        page.wait_for_function(
            "() => document.querySelector('[data-testid=language-content-preview]')"
            "?.textContent?.includes('该语言暂无内容。')",
            timeout=30000,
        )
        check("content zh empty preview", "zh · 0 条" in page.get_by_test_id("language-content-preview").inner_text())
        shot_at(page, "stage7-05-content-zh-empty.png", "[data-testid=language-content-preview]")

        # Reading list is filtered too.
        goto(page, "/reading")
        page.get_by_text("该语言（zh）暂无内容。", exact=True).wait_for(timeout=30000)
        check(
            "reading empty for zh content",
            page.locator(".reading-workbench").count() == 0,
        )
        shot(page, "stage7-06-reading-zh-empty.png")

        # 7. Restore content en and verify reading + English guidance explanation.
        goto(page, "/language")
        page.wait_for_selector("[data-testid=language-settings-page]", timeout=30000)
        page.get_by_test_id("quick-content-en").click()
        page.wait_for_function(
            "() => document.querySelectorAll('[data-testid=language-content-preview] .lang-content-list li').length > 0",
            timeout=30000,
        )

        goto(page, "/reading")
        page.wait_for_selector(".reading-workbench[data-document]", timeout=30000)
        page.wait_for_selector("[data-testid=guidance-tab-map]", timeout=30000)
        page.wait_for_function(
            "() => document.querySelector('.guidance-overview')?.textContent?.includes('structural sections')",
            timeout=30000,
        )
        overview = page.locator(".guidance-overview").inner_text()
        check("guidance explanation is English", "66 sentences" in overview, overview[:160])
        check("reading document loaded", bool(page.locator(".reading-workbench").get_attribute("data-document")))
        shot(page, "stage7-07-guidance-en.png")

        # Sidebar toggle updates both the panel and the persisted explanation language.
        page.locator(".guidance-lang").get_by_role("button", name="中", exact=True).click()
        page.wait_for_function(
            "() => document.querySelector('.guidance-overview')?.textContent?.includes('共 66 句')",
            timeout=30000,
        )
        check("guidance explanation is Chinese", "共 66 句" in page.locator(".guidance-overview").inner_text())
        check("explanation zh persisted", settings()["explanation_language"] == "zh")
        shot(page, "stage7-08-guidance-zh.png")

        # 8. Mobile layout has no horizontal overflow.
        mobile = browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=2,
            is_mobile=True,
            has_touch=True,
        )
        mobile.add_init_script(
            "window.localStorage.setItem('langlab.anonymous_id', %s);" % json.dumps(str(uuid.uuid4()))
        )
        mobile_page = mobile.new_page()
        mobile_page.on(
            "pageerror", lambda error: ERRORS.append(f"mobile: {error}")
        )
        goto(mobile_page, "/language")
        mobile_page.wait_for_selector("[data-testid=language-settings-page]", timeout=30000)
        overflow = mobile_page.evaluate(
            "() => document.documentElement.scrollWidth - window.innerWidth"
        )
        check("mobile no horizontal overflow", overflow <= 1, f"overflow={overflow}")
        check(
            "mobile pack cards visible",
            mobile_page.locator("[data-testid=pack-en]").count() == 1,
        )
        shot(mobile_page, "stage7-09-mobile-language.png", full_page=True)
        mobile.close()

        page.close()
        context.close()
        browser.close()

    state = db_state()
    check("switch events recorded", state["events"].get("language_switch", 0) >= 5, str(state["events"]))
    check("multi-base persisted", len([row for row in state["learners"] if row["role"] == "base"]) == 2, str(state["learners"]))
    check("multi-target persisted", len([row for row in state["learners"] if row["role"] == "target"]) == 2, str(state["learners"]))
    check(
        "missing key recorded per language",
        set(state["missing_by_language"]) >= {"zh", "en", "ja"},
        str(state["missing_by_language"]),
    )

    report = {
        "schema": "langlab-stage7-evidence/v1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "anonymous_id": ANON,
        "checks": CHECKS,
        "passed": len([item for item in CHECKS if item["ok"]]),
        "total": len(CHECKS),
        "console_errors": ERRORS,
        "db": state,
    }
    (OUT / "stage7-checks.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"checks: {report['passed']}/{report['total']} · errors: {len(ERRORS)}")
    if ERRORS:
        print("console errors:")
        for error in ERRORS:
            print(" ", error)


if __name__ == "__main__":
    main()
