"""Optional browser smoke test (not part of pytest). TEST-ONLY: run against ``tests/ui_harness.py`` (fake engine).

    .venv/bin/python tests/ui_harness.py /tmp/vcs-ui 8001 &
    pip install playwright && playwright install chromium
    python tests/ui_smoke.py http://127.0.0.1:8001

Checks that all 10 pages render without console errors and that a mixed Khmer/English generation works end to end
(job -> result card -> WAV download -> History). It proves the interface is wired up; it says nothing about speech quality.
"""

from __future__ import annotations

import sys

from playwright.sync_api import sync_playwright

PAGES = ["/", "/studio", "/cloning", "/voices", "/batch", "/editor", "/history", "/models", "/finetune", "/settings"]
TEXT = "Hello and welcome to the studio. សួស្តី ពិភពលោក។ This is a mixed sentence."


def main(base: str) -> int:
    problems: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1360, "height": 900}, accept_downloads=True)
        for path in PAGES:
            page = ctx.new_page()
            errors: list[str] = []
            page.on("console", lambda m, e=errors: e.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda x, e=errors: e.append(f"pageerror: {x}"))
            page.goto(base + path, wait_until="networkidle")
            if not page.locator("h1").count():
                problems.append(f"{path}: no heading")
            problems += [f"{path}: {e}" for e in errors]
            print(f"{'ok ' if not errors else 'BAD'} {path}")
            page.close()

        page = ctx.new_page()
        page.goto(base + "/studio", wait_until="networkidle")
        page.fill("#s-text", TEXT)
        page.get_by_role("button", name="Generate speech").click()
        page.get_by_role("button", name="WAV").wait_for(timeout=30000)
        with page.expect_download() as dl:
            page.get_by_role("button", name="WAV").click()
        print("download:", dl.value.suggested_filename)
        page.goto(base + "/history", wait_until="networkidle")
        if not page.get_by_text("Hello and welcome", exact=False).count():
            problems.append("history: generation missing")
        browser.close()
    print("PROBLEMS:" if problems else "all good", *problems, sep="\n")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8001"))
