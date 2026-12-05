"""Direct local Chrome/Edge Playwright QA. Set PYTHONPATH to the workspace tool install."""
import argparse
import csv
import json
from pathlib import Path
from time import perf_counter
import traceback

from playwright.sync_api import expect, sync_playwright

PAGES = {
    "01-overview": ("Overview", "Decision overview"),
    "02-demand": ("Demand & Forecast", "Demand & Forecast"),
    "03-policies": ("Policy Comparison", "Policy Comparison"),
    "04-what-if": ("What-if Lab", "What-if Lab"),
    "05-decision": ("Decision Explanation", "Decision Explanation"),
    "06-validation": ("Validation & Evidence", "Validation & Evidence"),
}
VIEWPORTS = ((1440, 900), (1920, 1080))
TIMEOUT = 480_000


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cold-url", required=True)
    parser.add_argument("--warm-url", required=True)
    parser.add_argument("--reference-url")
    parser.add_argument("--reuse-startup", type=Path, help="Reuse earlier cold and persistent-warm measurements.")
    parser.add_argument("--browser", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    parser.add_argument("--output", type=Path, default=Path("docs/repleniq-screenshots"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    metrics, errors, checks, geometry = {}, [], [], []
    if args.reuse_startup:
        prior = json.loads(args.reuse_startup.read_text(encoding="utf-8"))["timings_seconds"]
        metrics = {key: prior[key] for key in ("cold_start_seconds", "persistent_warm_start_seconds")}
    current_page = None
    stage = "start"
    failure = None

    def new_page(browser, size, label):
        context = browser.new_context(viewport={"width": size[0], "height": size[1]}, accept_downloads=True,
                                      color_scheme="dark" if size == VIEWPORTS[-1] and not label.startswith("reference-") else "light")
        context.route("https://**/*", lambda route: route.abort())
        page = context.new_page()
        page.set_default_timeout(18_000)
        page.on("pageerror", lambda error: errors.append({"context": label, "kind": "pageerror", "message": str(error)}))
        page.on("console", lambda event: errors.append({"context": label, "kind": "console", "message": event.text})
                if event.type == "error" and "ERR_FAILED" not in event.text else None)
        page.on("requestfailed", lambda request: errors.append(
            {"context": label, "kind": "requestfailed", "message": f"{request.url} {request.failure}"}
        ) if request.url.startswith("http://localhost") and request.failure != "net::ERR_ABORTED" else None)
        return page

    def ready(page, url, key):
        start = perf_counter()
        page.goto(url)
        expect(page.locator(".rq-status strong")).to_have_text("Simulation ready", timeout=TIMEOUT)
        expect(page.locator(".rq-hero-metrics").get_by_text("95.0013%", exact=True)).to_be_visible()
        metrics[key] = perf_counter() - start

    def nav(page, label, title=None):
        start = perf_counter()
        page.get_by_test_id("stSidebar").get_by_text(label, exact=True).click()
        expect(page.get_by_role("heading", level=1, name=title or ("Decision overview" if label == "Overview" else label))).to_be_visible()
        page.get_by_test_id("stMain").evaluate("(main) => main.scrollTop = 0")
        return perf_counter() - start

    def button(page, label):
        return page.get_by_role("button", name=label, exact=True)

    def preset(page, label, expected_inputs):
        submit = button(page, "Run comparison")
        previous_node = submit.element_handle()
        button(page, label).click()
        expect(page.locator(".rq-status strong")).to_have_text("Results stale")
        for field, value in expected_inputs.items():
            expect(page.get_by_role("textbox", name=field, exact=True)).to_have_value(value)
        page.wait_for_function("(old) => !old.isConnected", arg=previous_node)
        expect(submit).to_be_enabled()

    def run(page, label):
        start = perf_counter()
        button(page, "Run comparison").click()
        expect(page.get_by_text(label, exact=False).first).to_be_visible()
        return perf_counter() - start

    def profile_geometry(page, label):
        actual = page.evaluate("""() => {
          const box = (selector) => {
            const element = document.querySelector(selector);
            if (!element) return null;
            const r = element.getBoundingClientRect(), s = getComputedStyle(element);
            return {x:r.x, y:r.y, width:r.width, height:r.height, font:s.fontSize,
                    foreground:s.color, background:s.backgroundColor};
          };
          const main = document.querySelector('[data-testid=stMain]') || document.querySelector('main');
          return {viewport:[innerWidth,innerHeight], document_width:document.documentElement.scrollWidth,
            main_width:main?.clientWidth, main_scroll_width:main?.scrollWidth,
            nav:box('[data-testid=stSidebar], .sidebar'), title:box('h1'),
            image:box('img[src*="white-heart"], [data-testid=stImage] img'),
            chart_count:document.querySelectorAll('[data-testid=stVegaLiteChart], .bar-chart, .chart-grid').length};
        }""")
        geometry.append({"screen": label, **actual})
        if actual["document_width"] > actual["viewport"][0] + 2:
            raise AssertionError(f"Horizontal page overflow on {label}: {actual}")

    def capture(page, prefix, item):
        page.screenshot(path=args.output / f"{prefix}-{item}.png", animations="disabled")
        profile_geometry(page, f"{prefix}-{item}")

    def screen_ready(page, label):
        if label == "Overview":
            expect(page.locator(".rq-kpis")).to_be_visible()
            image = page.get_by_test_id("stImage").locator("img")
            expect(image).to_be_visible()
            image.evaluate("(asset) => asset.decode()")
        elif label == "Demand & Forecast":
            expect(page.get_by_text("Reference tolerance not met", exact=False)).to_be_visible()
            expect(page.get_by_test_id("stVegaLiteChart").get_by_role("img").first).to_be_visible(timeout=30_000)
            expect(page.get_by_role("button", name="Show/hide columns").first).to_be_visible(timeout=30_000)
        elif label == "Policy Comparison":
            expect(button(page, "Download candidates CSV")).to_be_visible(timeout=30_000)
            expect(page.get_by_test_id("stVegaLiteChart").get_by_role("img").first).to_be_visible(timeout=30_000)
        elif label == "What-if Lab":
            expect(page.get_by_role("textbox", name="Lead time", exact=True)).to_have_value("2")
            expect(button(page, "Run comparison")).to_be_visible()
        elif label == "Decision Explanation":
            approve = button(page, "Approve recommendation")
            expect(approve).to_be_enabled()
            expect(approve).to_have_css("background-color", "rgb(6, 123, 113)")
            expect(page.get_by_test_id("stMain")).to_have_css("background-color", "rgb(246, 248, 252)")
            left = page.locator(".st-key-rq_policy_Q").bounding_box()
            right = page.locator(".st-key-rq_policy_T").bounding_box()
            assert left and right and abs(left["y"] - right["y"]) < 2 and left["x"] < right["x"]
        else:
            button(page, "Show default replay").click()
            expect(page.get_by_text("93.18%", exact=True).first).to_be_visible()
            expect(page.get_by_text("95.25%", exact=True).first).to_be_visible()

    try:
        with sync_playwright() as play:
            browser = play.chromium.launch(
                executable_path=str(args.browser), headless=True,
                args=["--disable-background-networking", "--disable-breakpad", "--disable-crash-reporter",
                      "--disable-gpu", "--renderer-process-limit=2"],
                downloads_path=str(args.output.parent.parent / ".cache" / "repleniq-v2-tests"),
            )
            if not args.reuse_startup:
                stage = "optimized browser cold startup"
                current_page = new_page(browser, VIEWPORTS[0], "cold")
                ready(current_page, args.cold_url, "cold_start_seconds")
                current_page.context.close()
                stage = "persistent warm startup in second process"
                current_page = new_page(browser, VIEWPORTS[0], "persistent-warm")
                ready(current_page, args.warm_url, "persistent_warm_start_seconds")
                current_page.context.close()

            for size in VIEWPORTS:
                suffix = f"{size[0]}x{size[1]}"
                stage = f"implementation screenshots {suffix}"
                page = current_page = new_page(browser, size, suffix)
                ready(page, args.warm_url, f"warm_same_server_{suffix}_seconds")
                for item, (label, title) in PAGES.items():
                    start = perf_counter()
                    metrics[f"navigation_{suffix}_{item}_seconds"] = nav(page, label, title)
                    screen_ready(page, label)
                    metrics[f"section_ready_{suffix}_{item}_seconds"] = perf_counter() - start
                    expect(page.get_by_test_id("stException")).to_have_count(0)
                    capture(page, f"implemented-{suffix}", item)
                checks.append(f"Six implemented sections captured at {suffix}")
                page.context.close()

                if args.reference_url:
                    stage = f"reference screenshots {suffix}"
                    reference = current_page = new_page(browser, size, f"reference-{suffix}")
                    reference.goto(args.reference_url)
                    for item, (label, title) in PAGES.items():
                        reference.get_by_role("navigation", name="Primary navigation").get_by_role("button", name=label).click()
                        expect(reference.get_by_role("heading", level=1, name=title)).to_be_visible()
                        capture(reference, f"figma-v2-{suffix}", item)
                    checks.append(f"Six Figma V2 sections captured at {suffix}")
                    reference.context.close()

            for size in VIEWPORTS:
                viewport = f"{size[0]}x{size[1]}"
                stage = f"browser interactions {viewport}"
                page = current_page = new_page(browser, size, f"interactions-{viewport}")
                ready(page, args.warm_url, f"interaction_session_start_{viewport}_seconds")
                nav(page, "Decision Explanation")
                button(page, "Approve recommendation").click()
                expect(page.get_by_text("Approved · Run", exact=False)).to_be_visible()
                checks.append(f"{viewport} ? Fresh default approval")
                nav(page, "What-if Lab")
                preset(page, "Supplier delay", {"Lead time": "5"})
                nav(page, "Decision Explanation")
                expect(button(page, "Approve recommendation")).to_be_disabled()
                expect(button(page, "Record override")).to_be_disabled()
                nav(page, "Policy Comparison")
                expect(button(page, "Download candidates CSV")).to_have_count(0)
                nav(page, "What-if Lab")
                metrics[f"what_if_browser_{viewport}_seconds"] = run(page, "95.0328%")
                nav(page, "Policy Comparison")
                with page.expect_download() as pending:
                    button(page, "Download candidates CSV").click()
                download = pending.value
                with download.path().open(encoding="utf-8", newline="") as stream:
                    rows = list(csv.DictReader(stream))
                matching = next(row for row in rows if row["policy"] == "(Q,r) Q=701, r=2102")
                assert len(rows) == 30 and float(matching["aggregate_fill"]) == 0.9503284676134716
                assert "run-002" in download.suggested_filename
                checks.append(f"{viewport} ? Stale locks across navigation, supplier-delay run and correct downloaded CSV")

                nav(page, "What-if Lab")
                start_stock = page.get_by_role("textbox", name="Starting inventory", exact=True)
                start_stock.fill("")
                start_stock.press("Tab")
                expect(page.get_by_text("Invalid inputs", exact=True)).to_be_visible()
                expect(button(page, "Run comparison")).to_be_disabled()
                nav(page, "Decision Explanation")
                expect(button(page, "Approve recommendation")).to_be_disabled()
                nav(page, "What-if Lab")
                expect(page.get_by_role("textbox", name="Starting inventory", exact=True)).to_have_value("")
                stock = page.get_by_role("textbox", name="Starting inventory", exact=True)
                stock.fill("850")
                stock.press("Tab")
                expect(page.get_by_text("Results stale", exact=True)).to_be_visible()
                run(page, "Starting stock 850")
                expect(page.get_by_text("Active scenario · Custom planning", exact=True)).to_be_visible()
                checks.append(f"{viewport} ? Blank input and valid custom input executed")

                preset(page, "Service stress", {"Starting inventory": "0", "Target fill rate": "100.0"})
                run(page, "NO FEASIBLE CANDIDATE")
                expect(page.get_by_text("87.6763%", exact=False).first).to_be_visible()
                nav(page, "Decision Explanation")
                expect(button(page, "Approve recommendation")).to_be_disabled()
                override = button(page, "Record override")
                expect(override).to_be_disabled()
                box = page.get_by_test_id("stSelectbox").get_by_role("combobox")
                expect(box).to_have_value("")
                box.click()
                page.get_by_role("option").first.click()
                expect(page.get_by_text("This override fails", exact=False)).to_be_visible()
                expect(override).to_be_disabled()
                confirmation = page.get_by_text("I accept the below-target service risk", exact=True)
                confirmation.click()
                expect(override).to_be_enabled()
                box.click()
                page.get_by_role("option").nth(1).click()
                expect(override).to_be_disabled()
                expect(page.get_by_role("checkbox", name="I accept the below-target service risk")).not_to_be_checked()
                confirmation.click()
                expect(override).to_be_enabled()
                override.click()
                expect(page.get_by_text("Overridden · Run", exact=False)).to_be_visible()
                box.click()
                page.get_by_role("option").nth(2).click()
                expect(page.get_by_role("checkbox", name="I accept the below-target service risk")).not_to_be_checked()
                expect(override).to_be_disabled()
                expect(page.get_by_text("Recorded override misses", exact=False)).to_be_visible()
                capture(page, f"implemented-{viewport}", "warned-override")
                nav(page, "Validation & Evidence")
                button(page, "Show default replay").click()
                expect(page.get_by_text("93.18%", exact=True)).to_be_visible()
                expect(page.get_by_text("95.25%", exact=True)).to_be_visible()
                nav(page, "What-if Lab")
                preset(page, "Default planning", {"Lead time": "2", "Starting inventory": "700"})
                run(page, "95.0013%")
                expect(page.get_by_text("Active scenario · Default planning", exact=True)).to_be_visible()
                expect(page.get_by_test_id("stException")).to_have_count(0)
                checks.append(f"{viewport} ? Service stress, failed-target override, frozen replay and default preset")
                page.context.close()
            browser.close()
    except Exception:
        failure = traceback.format_exc()
        if current_page is not None and not current_page.is_closed():
            try:
                current_page.screenshot(path=args.output / "browser-failure.png")
            except Exception:
                pass
    finally:
        result = {"status": "fail" if failure or errors else "pass", "stage": stage, "failure": failure,
                  "timings_seconds": metrics, "checks": checks, "browser_errors": errors, "geometry": geometry}
        (args.output / "browser-qa.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({k: v for k, v in result.items() if k != "geometry"}, indent=2))
    if failure or errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
