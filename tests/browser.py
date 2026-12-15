"""Run after the production build. Local fixture DB and two isolated browser contexts."""

import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import sleep

import uvicorn
from playwright.sync_api import sync_playwright

from kahiye.api import app
from kahiye.db import Config, sessions, settings
from kahiye.ingest import ingest


class Static(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory="web/dist", **kwargs)

    def do_GET(self):
        if self.path == "/operator":
            self.path = "/"
        super().do_GET()

    def log_message(self, *args):
        pass


def run():
    assert settings().app_mode == "fixture"
    assert Path("web/dist/index.html").is_file()
    folder = Path("artifacts")
    folder.mkdir(exist_ok=True)
    with sessions()() as db:
        before = db.get(Config, "active")
    api = uvicorn.Server(uvicorn.Config(app, port=8000, log_level="error", access_log=False))
    web = ThreadingHTTPServer(("127.0.0.1", 5173), Static)
    ingest(False)
    try:
        threading.Thread(target=api.run, daemon=True).start()
        threading.Thread(target=web.serve_forever, daemon=True).start()
        for _ in range(100):
            if api.started:
                break
            sleep(0.1)
        assert api.started
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            recording = "--record" in sys.argv
            size = {"width": 1380, "height": 920}
            video = (
                {"record_video_dir": str(folder / "raw"), "record_video_size": size}
                if recording
                else {}
            )
            page = browser.new_page(viewport=size, **video)
            page.set_default_timeout(15000)
            url = "http://127.0.0.1:5173"
            page.goto(url)
            if recording:
                page.add_style_tag(
                    content='aside form strong { visibility:hidden!important } aside form strong::after { visibility:visible; content:"Private"; }'
                )
            page.evaluate("document.fonts.ready")

            def capture(name):
                page.screenshot(path=folder / (name + ".png"), full_page=True)
                if recording:
                    page.wait_for_timeout(2250)

            def send(text):
                page.get_by_label("Message").fill(text)
                page.get_by_label("Send", exact=True).click()

            capture("caller")
            page.get_by_text("Zero balance account", exact=True).click()
            page.get_by_text("Sources", exact=False).first.click()
            page.get_by_text("Independent fixture / basic", exact=True).wait_for()
            capture("knowledge")
            page.get_by_text("Get demo code").click()
            code = page.locator("aside strong").text_content()
            page.get_by_label("Verification code").fill(code)
            page.get_by_role("button", name="Verify", exact=True).click()
            page.get_by_text("Demo 001 verified").wait_for()
            assert code not in page.locator("body").inner_text()
            send("Mera balance 4512 batao")
            page.get_by_text("28,450.75", exact=False).wait_for()
            capture("balance")
            send("Disable ATM on my debit card")
            page.get_by_role("button", name="Confirm", exact=True).wait_for()
            capture("proposal")
            page.get_by_role("button", name="Confirm", exact=True).click()
            page.get_by_text("Confirmed · Disabled").wait_for()
            capture("receipt")
            page.get_by_text("Ask for human help").click()
            page.get_by_text("In the simulated support queue", exact=False).wait_for()
            assert page.request.get("http://127.0.0.1:8000/queue").status == 401
            op = browser.new_page(viewport={"width": 1380, "height": 920})
            op.goto(url + "/operator")
            op.get_by_label("Private access key").fill(
                settings().admin_bootstrap_secret.get_secret_value()
            )
            op.get_by_text("Sign in", exact=True).click()
            op.get_by_role("button", name="Accept").first.click()
            op.get_by_text("executed", exact=True).wait_for()
            op.screenshot(path=folder / "operator.png", full_page=True)
            page.get_by_text("Operator accepted", exact=False).wait_for()
            if recording:
                page.wait_for_timeout(2300)
            page.get_by_text("End session").click()
            page.get_by_text("Start call").wait_for()
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            capture("mobile")
            if recording:
                video = page.video
                page.close()
                video.save_as(folder / "Kahiye-text-demo.webm")
                video.delete()
            op.close()
            if not recording:
                page.close()
            browser.close()
            print("PASS: two browser contexts, text mode")
    finally:
        api.should_exit = True
        web.shutdown()
        web.server_close()
        if before:
            with sessions().begin() as db:
                db.merge(before)


if __name__ == "__main__":
    run()
