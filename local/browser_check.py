"""Open demo.html in headless Chromium, let it play its demo, and report its verdict.

    uvx --with playwright python rosh-lang/local/browser_check.py [screenshot.png]

Uses the system Chromium (CHROMIUM=/path to change it). Serves the repo root itself. Needs the
network once, for three.js from the CDN: Rosh in the page needs no server.
"""
import functools
import http.server
import os
import pathlib
import sys
import threading

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[2]


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/rosh-lang/local/demo.html?selftest"
    errors = []
    with sync_playwright() as p:
        chromium = os.environ.get("CHROMIUM", "/usr/bin/chromium")
        if os.path.exists(chromium):   # the Pi
            browser = p.chromium.launch(executable_path=chromium,
                                        args=["--no-sandbox", "--enable-unsafe-swiftshader", "--use-angle=swiftshader"])
        else:                          # a Mac: Playwright's own WebKit
            browser = p.webkit.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_function("document.title.startsWith('SELFTEST')", timeout=60000)
        except Exception:
            pass
        title = page.title()
        if len(sys.argv) > 1:
            page.wait_for_timeout(1000)
            page.screenshot(path=sys.argv[1])
        browser.close()
    server.shutdown()
    print(title if title.startswith("SELFTEST") else "SELFTEST FAIL: no verdict (" + "; ".join(errors)[:300] + ")")
    sys.exit(0 if title.startswith("SELFTEST PASS") and not errors else 1)


if __name__ == "__main__":
    main()
