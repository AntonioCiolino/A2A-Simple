"""Screenshots and an animated GIF of the live graph with messages in motion, for the README.
Needs the app running (uv run python -m src.main), Playwright's Chromium and ffmpeg (for the GIF):
  uv run --with playwright python scripts/screenshots.py [http://127.0.0.1:8000]
Writes docs/images/*.png and docs/images/flow.gif. Sends real requests, so balances and the event log change.
Each frame is taken when a travelling dot's label appears (see .dotlabel in src/ui/static/graph.js), not after a
fixed delay, because dots play one after another."""
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
OUT = Path(__file__).resolve().parent.parent / "docs" / "images"
VIEW = {"width": 1440, "height": 900}
# (request, [(label regex, file)]): one frame per stage of the request's path through the system
SCENES = [
    ("add 20 to tom", [(r"^add 20 to tom", "01-request-enters-bus.png"),
                       (r"^(laya|openai|stub):", "02-planner-picks-agent.png"),
                       (r"^A2A notifier", "03-agent-to-agent-funds-notifier.png"),
                       (r"^result:", "04-result-returns.png")]),
    ("paint the moon", [(r"dead|no_route|no agent", "05-dead-letter.png")]),
]


def send(page, text: str) -> None:
    page.evaluate("t => fetch('/messages', {method: 'POST', headers: {'content-type': 'application/json'},"
                  " body: JSON.stringify({text: t})})", text)


def wait_label(page, pattern: str, timeout: float = 25) -> str | None:
    """Text of the first travelling-dot label matching `pattern`, as soon as it is on screen; None on timeout."""
    end = time.time() + timeout
    while time.time() < end:
        for text in page.evaluate("[...document.querySelectorAll('.dotlabel')].map(e => e.textContent)"):
            if re.search(pattern, text, re.I):
                return text
        time.sleep(0.05)
    return None


def open_graph(page) -> None:
    page.goto(BASE)
    page.wait_for_selector("#graph g")
    time.sleep(2)  # layout settles


def stills(browser) -> None:
    page = browser.new_page(viewport=VIEW, device_scale_factor=2)
    open_graph(page)
    page.screenshot(path=OUT / "00-system-at-rest.png")
    for text, stages in SCENES:
        send(page, text)
        for pattern, name in stages:
            label = wait_label(page, pattern)
            if label is None:
                print(f"skipped {name}: no label matching {pattern!r}")
                continue
            time.sleep(0.25)  # dot a little way along its edge
            page.screenshot(path=OUT / name)
            print(f"{name}: {label}")
        wait_label(page, r"^result:|dead|no_route", 25)
        time.sleep(2)
    page.close()


def gif(browser) -> None:
    """Video of one request end to end, converted to a GIF with ffmpeg."""
    if not shutil.which("ffmpeg"):
        print("skipped flow.gif: ffmpeg not found")
        return
    with tempfile.TemporaryDirectory() as tmp:
        ctx = browser.new_context(viewport=VIEW, record_video_dir=tmp, record_video_size=VIEW)
        page = ctx.new_page()
        open_graph(page)
        send(page, "add 5 to tom")
        wait_label(page, r"^result:", 30)
        time.sleep(2.5)
        video = page.video.path()
        ctx.close()
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1.5", "-i", video, "-vf",
                        "fps=12,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse",
                        str(OUT / "flow.gif")], check=True)
    print("flow.gif")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        stills(browser)
        gif(browser)
        browser.close()


if __name__ == "__main__":
    main()
