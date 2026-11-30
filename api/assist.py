"""Local, visible browser assistance for an employer form the applicant may fill."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

from .jobs import ATS, allowed


def help_apply(bundle_path, resume=None):
    bundle = json.loads(Path(bundle_path).read_text())
    url = bundle["url"]
    host = urlsplit(url).hostname
    if host not in ATS or not allowed(url):
        raise ValueError("Use the direct employer link for this application.")
    if resume:
        resume = Path(resume).resolve(strict=True)
        if resume.suffix.casefold() not in {".pdf", ".docx"}:
            raise ValueError("Use a PDF or DOCX resume.")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        page = browser.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=20000)
        if urlsplit(page.url).hostname != host:
            print("The page changed origin. Continue manually in the browser.")
        elif page.locator('iframe[src*="captcha"], iframe[src*="recaptcha"], iframe[src*="challenge"]').count() or page.get_by_text("verify you are human", exact=False).count():
            print("Verification detected. Continue manually in the browser.")
        else:
            for label, key in (("Full name", "name"), ("Email", "email"), ("Email address", "email"), ("Phone number", "phone")):
                field = page.get_by_label(label, exact=True)
                if bundle.get(key) and field.count() == 1 and field.is_visible() and field.is_editable() and urlsplit(page.url).hostname == host:
                    field.fill(bundle[key])
            field = page.get_by_label("Cover letter", exact=True)
            if field.count() == 1 and field.is_visible() and field.is_editable() and allowed(page.url) and urlsplit(page.url).hostname == host:
                field.fill(bundle["draft"]["cover_letter"])
            if resume:
                upload = page.locator('input[type=file][name="resume"]')
                if upload.count() == 1 and allowed(page.url) and urlsplit(page.url).hostname == host:
                    upload.set_input_files(str(resume))
        input("Review, attach your resume and submit yourself if appropriate. Press Enter here to close the browser.")
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("handoff", help="Approved job handoff JSON file")
    parser.add_argument("--permitted", action="store_true", help="Confirm the employer permits automated form assistance")
    parser.add_argument("--resume", help="Optional local PDF or DOCX file to attach")
    arguments = parser.parse_args()
    if not arguments.permitted:
        parser.error("Check the employer terms and confirm permission with --permitted.")
    help_apply(arguments.handoff, arguments.resume)
