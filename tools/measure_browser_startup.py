"""Measure a fresh server and a second connection to the same server."""
import argparse
import json
from pathlib import Path
from time import perf_counter

from playwright.sync_api import expect, sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("url")
parser.add_argument("output", type=Path)
parser.add_argument("--browser", default=r"C:\Program Files\Google\Chrome\Application\chrome.exe")
args = parser.parse_args()
results = {}

with sync_playwright() as play:
    browser = play.chromium.launch(executable_path=args.browser, headless=True,
                                   args=["--disable-background-networking", "--disable-breakpad"])
    for mode in ("cold", "warm_same_server"):
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(20_000)
        start = perf_counter()
        page.goto(args.url)
        expect(page.locator(".rq-status strong")).to_have_text("Simulation ready", timeout=480_000)
        results[f"{mode}_startup_seconds"] = perf_counter() - start
        if mode == "cold":
            start = perf_counter()
            page.get_by_test_id("stSidebar").get_by_text("What-if Lab", exact=True).click()
            expect(page.get_by_role("heading", level=1, name="What-if Lab")).to_be_visible()
            results["navigation_seconds"] = perf_counter() - start
            page.get_by_role("button", name="Supplier delay", exact=True).click()
            expect(page.locator(".rq-status strong")).to_have_text("Results stale")
            start = perf_counter()
            page.get_by_role("button", name="Run comparison", exact=True).click()
            expect(page.locator(".rq-hero-metrics").get_by_text("95.0328%", exact=True)).to_be_visible()
            results["what_if_seconds"] = perf_counter() - start
        page.context.close()
    browser.close()

args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
print(json.dumps(results))
