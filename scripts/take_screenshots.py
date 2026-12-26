"""Take README screenshots of the running UI (synthetic demo data only).

Usage:
    python3 scripts/take_screenshots.py [--base http://localhost:8204]

Requires: pip install playwright && python -m playwright install chromium
Signs in as the demo identity ic-rivera (incident commander) and saves PNGs
to docs/screenshots/.
"""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"
QUESTION = "Why does POST /v1/orders return 5xx since the 7c0e9b4 deploy?"


def menu(page, label):
    page.locator("button.nav-item", has_text=label).first.click()
    page.wait_for_timeout(400)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://localhost:8204")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(args.base)
        page.get_by_label("demo identity").select_option("ic-rivera")
        page.wait_for_timeout(800)

        # 1. Ask the assistant: incident question with the answer rendered
        menu(page, "Ask the assistant")
        page.get_by_label("question").fill(QUESTION)
        page.get_by_role("button", name="Ask", exact=True).click()
        page.wait_for_selector("text=Claims", timeout=60000)
        page.wait_for_timeout(600)
        page.screenshot(path=str(OUT / "01-ask-incident.png"), full_page=True)

        # 2. Knowledge Base: architecture on About this Project
        menu(page, "About this Project")
        page.wait_for_timeout(600)
        page.screenshot(path=str(OUT / "02-kb-about-architecture.png"), full_page=True)

        # 3. Repositories and indexing
        menu(page, "Repositories & indexing")
        page.wait_for_timeout(600)
        page.screenshot(path=str(OUT / "03-repositories-indexing.png"), full_page=True)

        # 4. Access and policy
        menu(page, "Access & policy")
        page.wait_for_timeout(600)
        page.screenshot(path=str(OUT / "04-access-policy.png"), full_page=True)

        # 5. API reference
        menu(page, "API reference")
        page.wait_for_timeout(600)
        page.screenshot(path=str(OUT / "05-api-reference.png"), full_page=True)

        # 6. Check My Understanding (last menu item)
        menu(page, "Check My Understanding")
        page.wait_for_timeout(600)
        page.screenshot(path=str(OUT / "06-check-my-understanding.png"), full_page=True)

        browser.close()
    print(f"saved screenshots to {OUT}")


if __name__ == "__main__":
    main()
