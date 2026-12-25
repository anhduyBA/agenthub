"""Trọn luồng vòng loại bằng trình duyệt thật, bấm trên web như ba vai sẽ bấm.

Nộp -> từ chối -> nộp lại -> duyệt -> ghép máy bằng đúng lệnh web đưa ra -> thuê -> chạy ->
biên lai -> huỷ -> ngắt máy. Cần DB mới, 3 tài khoản demo và AGENTHUB_SEED_PASSWORD.

    python -m pip install -r scripts/e2e/requirements-web.txt && python -m playwright install chromium
    python -m scripts.e2e.web_flow --web-url http://localhost:3000
"""

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import Browser, Page, expect, sync_playwright

from agenthub_host.cli import server_url

from .full_flow import AGENT, EXAMPLES
from .scenario1 import ROOT, require

NAME = "Invoice Reader"
SLOW_SECONDS = 35  # Dài hơn 30 giây chờ mặc định của proxy trong Next.
MANIFEST = EXAMPLES / AGENT / "agenthub.yaml"


def host_config(folder: Path, delay: int) -> Path:
    """Agent mẫu thật, chờ `delay` giây trước khi chạy để kịp bấm huỷ."""
    script = folder / f"agent{delay}.py"
    script.write_text(
        "import runpy, sys, time\n"
        f"time.sleep({delay})\n"
        f"sys.path.insert(0, {str(EXAMPLES)!r})\n"
        f"sys.argv = ['local_process.py', {AGENT!r}]\n"
        f"runpy.run_path({str(EXAMPLES / 'local_process.py')!r}, run_name='__main__')\n",
        encoding="utf8",
    )
    config = folder / f"host{delay}.toml"
    command = json.dumps(["python", str(script)])
    config.write_text(
        f"[[agents]]\nmanifest = {json.dumps(str(MANIFEST))}\ncommand = {command}\n"
        'env = ["AGENTHUB_MODEL", "AGENTHUB_MODEL_KEY", "AGENTHUB_FAKE_MODEL"]\n',
        encoding="utf8",
    )
    return config


@contextmanager
def serving(home: Path, config: Path):
    cli = [sys.executable, "-m", "agenthub_host.cli", "host", "serve"]
    process = subprocess.Popen(
        [*cli, "--home", str(home), "--config", str(config)], cwd=ROOT
    )
    try:
        yield
    finally:
        process.terminate()
        process.wait(15)


class Web:
    def __init__(self, browser: Browser, url: str, shots: Path | None):
        self.browser, self.url, self.shots = browser, url, shots
        self.problems: list[str] = []

    def login(self, name: str, role: str) -> Page:
        password = (
            os.getenv(f"AGENTHUB_SEED_PASSWORD_{role}")
            or os.environ["AGENTHUB_SEED_PASSWORD"]
        )
        page = self.browser.new_context(ignore_https_errors=True).new_page()
        page.set_default_timeout(20_000)
        page.on("pageerror", lambda error: self.problems.append(f"{name}: {error}"))
        page.goto(f"{self.url}/login")
        page.get_by_label("Email").fill(f"{name}@agenthub.local")
        page.get_by_label("Password").fill(password)
        page.get_by_role("button", name="Log in").click()
        page.wait_for_url(re.compile(r"/(catalog|developer|admin/review)$"))
        return page

    def shot(self, page: Page, name: str) -> None:
        """Chụp desktop và điện thoại, và báo nếu trang tràn ngang trên điện thoại."""
        wide = page.viewport_size
        for label, width in (("desktop", 1280), ("mobile", 375)):
            page.set_viewport_size({"width": width, "height": 800})
            page.wait_for_timeout(200)
            if self.shots:
                page.screenshot(path=self.shots / f"{name}-{label}.png", full_page=True)
        extra = page.evaluate(
            "document.documentElement.scrollWidth - document.documentElement.clientWidth"
        )
        if extra > 0:
            self.problems.append(f"{name}: overflows {extra} px at 375 px")
        page.set_viewport_size(wide)


def confirm(page: Page, action: str) -> None:
    page.get_by_role("dialog").get_by_role("button", name=action, exact=True).click()


def submit(page: Page, version: str) -> None:
    text = MANIFEST.read_text(encoding="utf8")
    text = re.sub(r"(?m)^(  version: ).*$", rf"\g<1>{version}", text, count=1)
    page.get_by_label("Manifest (YAML or JSON)").fill(text)
    page.get_by_role("button", name="Submit for review").click()
    confirm(page, "Submit for review")
    expect(
        page.get_by_text(f"{NAME} {version} is submitted for review.")
    ).to_be_visible()


def review(page: Page, version: str, action: str, reason: str) -> None:
    page.reload()
    card = page.get_by_role("article").filter(
        has=page.get_by_role("heading", name=f"{NAME} {version}")
    )
    card.get_by_role("button", name=action).click()
    expect(card.get_by_text("Enter a reason before you decide.")).to_be_visible()
    card.get_by_label("Reason").fill(reason)
    card.get_by_role("button", name=action).click()
    confirm(page, action)
    expect(card).to_be_hidden()


def row(page: Page, version: str):
    return page.get_by_role("listitem").filter(has_text=f"{NAME} {version}")


def pair(page: Page, home: Path) -> None:
    page.get_by_role("button", name="Pair a machine").click()
    page.get_by_role("button", name="Create code").click()
    dialog = page.get_by_role("dialog")
    command = dialog.locator("code").inner_text()
    words = shlex.split(command)
    require(words[:3] == ["agenthub", "host", "login"], f"Unexpected {command}")
    subprocess.run(
        [sys.executable, "-m", "agenthub_host.cli", *words[1:]]
        + ["--home", str(home), "--name", "web-flow", "--token-file"],
        cwd=ROOT,
        check=True,
    )
    expect(page.get_by_text("web-flow is paired.")).to_be_visible()


def new_task(page: Page) -> None:
    page.get_by_role("button", name="Use sample invoice").click()
    page.get_by_role("button", name="Submit task").click()
    confirm(page, "Submit task")
    page.wait_for_url(re.compile(r"/tasks/[0-9a-f-]{36}$"))


def finished(page: Page, *texts: str, seconds: int = 30) -> None:
    for text in texts:
        expect(page.get_by_text(text).first).to_be_visible(timeout=seconds * 1000)


def rehearse(web: Web, folder: Path) -> None:
    developer = web.login("developer", "DEVELOPER")
    admin = web.login("admin", "ADMIN")
    renter = web.login("enduser", "END_USER")

    submit(developer, "0.0.9")
    expect(row(developer, "0.0.9").get_by_text("In review")).to_be_visible()
    web.shot(admin, "review")
    review(admin, "0.0.9", "Reject", "Please raise the version")
    submit(developer, "0.1.0")
    review(admin, "0.1.0", "Approve", "Checked schema and disclosure")
    developer.reload()
    expect(row(developer, "0.0.9").get_by_text("Rejected")).to_be_visible()
    expect(row(developer, "0.1.0").get_by_text("Published")).to_be_visible()
    print("PASS submit, reject, approve")

    renter.goto(f"{web.url}/admin/review")
    expect(renter.get_by_role("button", name="Approve")).to_have_count(0)
    renter.goto(f"{web.url}/catalog")
    renter.get_by_text(NAME).first.click()
    renter.get_by_role("checkbox").check()
    rent = renter.get_by_role("button", name="Rent this agent")
    expect(rent).to_be_disabled()  # Máy chưa online.
    print("PASS roles and offline listing")

    home = folder / "home"
    pair(developer, home)
    with serving(home, host_config(folder, 0)):
        developer.reload()
        expect(developer.get_by_text("Online", exact=True).first).to_be_visible()
        web.shot(developer, "developer")
        renter.reload()
        expect(renter.get_by_text("Online", exact=True)).to_be_visible()
        web.shot(renter, "agent")
        renter.get_by_role("checkbox").check()
        rent.click()
        renter.wait_for_url(re.compile(r"/new-task$"))
        rental = renter.url
        web.shot(renter, "new-task")
        new_task(renter)
        finished(renter, "INV-2041", "You were charged 5.00 USD.", "AgentHub fee")
        web.shot(renter, "receipt")
        renter.reload()  # Mở lại trang phải ra đúng kết quả cũ.
        finished(renter, "INV-2041", "You were charged 5.00 USD.")
        developer.reload()
        expect(developer.get_by_text("4.25 USD").first).to_be_visible()
        print("PASS rent, run, receipt, earnings")

    with serving(home, host_config(folder, SLOW_SECONDS)):
        renter.goto(rental)
        expect(renter.get_by_text("Online", exact=True)).to_be_visible()
        new_task(renter)
        renter.get_by_role("button", name="Cancel task").click()
        confirm(renter, "Cancel task")
        finished(renter, "You were not charged.")
        print("PASS cancel for free")
        renter.goto(rental)
        new_task(renter)
        finished(renter, "INV-2041", "You were charged 5.00 USD.", seconds=60)
        print(f"PASS {SLOW_SECONDS} s task keeps its live progress")

    renter.goto(rental)
    new_task(renter)
    finished(renter, "You were not charged.")
    print("PASS offline machine, not charged")
    renter.goto(f"{web.url}/tasks")
    expect(renter.locator("a[href^='/tasks/']")).to_have_count(4)
    web.shot(renter, "tasks")
    renter.goto(f"{web.url}/catalog")
    expect(renter.get_by_text(NAME).first).to_be_visible()
    web.shot(renter, "catalog")

    developer.get_by_role("button", name="Disconnect web-flow").click()
    confirm(developer, "Disconnect")
    expect(developer.get_by_text("web-flow is disconnected.")).to_be_visible()
    print("PASS disconnect")
    renter.get_by_role("button", name="Log out").click()
    renter.wait_for_url(re.compile(r"/login"))
    require(not web.problems, "Browser problems: " + "; ".join(web.problems))
    print("PASS no page errors, no horizontal overflow at 375 px")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--web-url", required=True, type=server_url)
    parser.add_argument("--shots", type=Path, help="thư mục lưu ảnh màn hình")
    args = parser.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    expect.set_options(timeout=20_000)  # Web hỏi lại trạng thái máy mỗi 15 giây.
    with (
        sync_playwright() as playwright,
        tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder,
    ):
        browser = playwright.chromium.launch()
        rehearse(Web(browser, args.web_url, args.shots), Path(folder))
    return 0


if __name__ == "__main__":
    sys.exit(main())
