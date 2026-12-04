"""Verify the local Glyph CPU demo in isolated headless Chrome."""

import argparse
from pathlib import Path

from fontTools.ttLib import TTFont
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parent
PAGE = ROOT / "docs" / "index.html"
FONT = ROOT / "docs" / "glyphcpu.ttf"
PROGRAM = "=F +1 ? +7 ^3"
EDITED_PROGRAM = "=E +1 ? +7 ^3"

TRACE_GLYPHS = {
    PROGRAM: [
        "tok_set_F", "trace_F", "space", "tok_add_1", "trace_0", "space",
        "question", "trace_wait", "space", "tok_add_7", "trace_skip", "space",
        "tok_xor_3", "trace_3",
    ],
    EDITED_PROGRAM: [
        "tok_set_E", "trace_E", "space", "tok_add_1", "trace_F", "space",
        "question", "trace_F", "space", "tok_add_7", "trace_6", "space",
        "tok_xor_3", "trace_5",
    ],
}


def width_of(editor):
    return editor.evaluate(
        "e => { const r=document.createRange(); r.selectNodeContents(e); "
        "return r.getBoundingClientRect().width; }"
    )


def expected_width(font, glyph_names, css_size):
    advances = [font["hmtx"][name][0] for name in glyph_names]
    units = sum(advances)
    return units, units * css_size / font["head"].unitsPerEm


def clear_selection(page):
    page.evaluate("() => { getSelection().removeAllRanges(); document.activeElement.blur(); }")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--artifacts",
        type=Path,
        help="directory for desktop/mobile screenshots and optional PDF",
    )
    parser.add_argument(
        "--pdf",
        action="store_true",
        help="export the unchanged default page as glyphcpu-print.pdf (requires --artifacts)",
    )
    args = parser.parse_args()
    if args.pdf and args.artifacts is None:
        parser.error("--pdf requires --artifacts <directory>")
    if not FONT.is_file():
        parser.error(f"Font file not found: {FONT}")
    if args.artifacts:
        args.artifacts.mkdir(parents=True, exist_ok=True)

    font = TTFont(str(FONT))
    plain_glyphs = [font.getBestCmap()[ord(char)] for char in PROGRAM]
    plain_units = sum(font["hmtx"][name][0] for name in plain_glyphs)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome",
            headless=True,
            chromium_sandbox=True,
            args=["--disable-background-networking"],
        )
        try:
            page = browser.new_page(
                viewport={"width": 1280, "height": 900}, offline=True
            )
            page.route("**/count.js", lambda route: route.abort())
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(PAGE.as_uri(), wait_until="domcontentloaded")
            page.evaluate("() => document.fonts.ready.then(() => true)")

            editor = page.locator(".editable")
            scripts = page.locator("script")
            assert scripts.count() == 1, "Only the analytics script should be present"
            assert scripts.get_attribute("src") == "//gc.zgo.at/count.js"
            assert scripts.get_attribute("data-goatcounter") == "https://aixp.goatcounter.com/count"
            assert not scripts.text_content().strip(), "Unexpected inline script"
            assert editor.count() == 1, "Expected one live editable trace"
            assert editor.evaluate(
                "e => e.childNodes.length === 1 && e.firstChild.nodeType === Node.TEXT_NODE"
            ), "Program must be one unbroken text node"
            assert editor.inner_text() == PROGRAM, (
                f"Unexpected source text: {editor.inner_text()!r}"
            )
            assert page.locator("a[download]").get_attribute("href") == "glyphcpu.ttf"
            assert page.evaluate(
                'document.fonts.check(\'30px "Glyph CPU"\')'
            ), "Custom font did not load"

            clear_selection(page)
            desktop_image = page.screenshot(full_page=True)
            shaped_image = editor.screenshot()
            if args.artifacts:
                (args.artifacts / "glyphcpu-desktop.png").write_bytes(desktop_image)
            if args.pdf:
                page.pdf(
                    path=str(args.artifacts / "glyphcpu-print.pdf"),
                    print_background=True,
                )

            page.locator('label[for="plain"]').click()
            off_features = editor.evaluate(
                "e => getComputedStyle(e).fontFeatureSettings"
            )
            assert '"calt" 0' in off_features, "Toggle did not disable calt"
            plain_image = editor.screenshot()
            assert plain_image != shaped_image, "Disabling calt did not change rendering"
            plain_width = width_of(editor)
            css_size = editor.evaluate("e => parseFloat(getComputedStyle(e).fontSize)")
            expected_plain_width = plain_units * css_size / font["head"].unitsPerEm
            assert abs(plain_width - expected_plain_width) <= 2, (
                f"Calt-off advance mismatch: CSS {plain_width:.2f}px vs cmap/hmtx "
                f"{plain_units} units = {expected_plain_width:.2f}px"
            )

            page.locator('label[for="plain"]').click()
            restored_features = editor.evaluate(
                "e => getComputedStyle(e).fontFeatureSettings"
            )
            assert not page.locator("#plain").is_checked() and '"calt" 0' not in restored_features, (
                "Toggle did not restore calt"
            )
            css_size = editor.evaluate("e => parseFloat(getComputedStyle(e).fontSize)")
            original_units, expected_original_width = expected_width(
                font, TRACE_GLYPHS[PROGRAM], css_size
            )
            original_width = width_of(editor)
            assert abs(original_width - expected_original_width) <= 2, (
                f"Shaped advance mismatch: CSS {original_width:.2f}px vs hmtx "
                f"{original_units} units = {expected_original_width:.2f}px "
                f"at {css_size:g}px"
            )

            page.evaluate(
                """() => {
                  document.addEventListener('copy', e => {
                    window.__capturedCopy = String(getSelection());
                    e.preventDefault();
                  }, { once: true });
                  const range = document.createRange();
                  range.selectNodeContents(document.querySelector('.editable'));
                  const sel = getSelection(); sel.removeAllRanges(); sel.addRange(range);
                }"""
            )
            page.keyboard.press("Control+C")
            copied = page.evaluate("window.__capturedCopy || null")
            assert copied == PROGRAM, f"Copy selection differed: {copied!r}"

            page.locator("h1").click()
            page.set_viewport_size({"width": 375, "height": 812})
            page.wait_for_timeout(100)
            mobile_image = page.screenshot(full_page=True)
            if args.artifacts:
                (args.artifacts / "glyphcpu-mobile.png").write_bytes(mobile_image)
            overflow = page.evaluate(
                "document.documentElement.scrollWidth > document.documentElement.clientWidth"
            )
            offenders = page.evaluate(
                """() => [...document.querySelectorAll('body *')].map(e => {
                  const r=e.getBoundingClientRect();
                  return {tag:e.tagName, cls:e.className?.toString(),
                    text:e.innerText?.slice(0,40), left:r.left, right:r.right, width:r.width};
                }).filter(x => x.right > innerWidth + 1 || x.left < -1).slice(0,12)"""
            )
            assert not overflow, (
                f"Page overflows horizontally at 375px; elements beyond viewport: {offenders}"
            )

            page.set_viewport_size({"width": 1280, "height": 900})
            editor.fill(EDITED_PROGRAM)
            page.locator("h1").click()
            page.wait_for_timeout(120)
            clear_selection(page)
            changed_image = editor.screenshot()
            assert editor.inner_text() == EDITED_PROGRAM, (
                "Contenteditable did not accept the same-length edit"
            )
            assert len(EDITED_PROGRAM) == len(PROGRAM)
            assert changed_image != shaped_image, (
                "Same-length F-to-E edit did not change the rendered trace"
            )
            edited_units, expected_edited_width = expected_width(
                font, TRACE_GLYPHS[EDITED_PROGRAM], css_size
            )
            edited_width = width_of(editor)
            assert abs(edited_width - expected_edited_width) <= 2, (
                f"Edited shaped advance mismatch: CSS {edited_width:.2f}px vs hmtx "
                f"{edited_units} units = {expected_edited_width:.2f}px"
            )
            assert not errors, f"Browser errors: {errors}"

            print(f"Chrome {browser.version} / {page.evaluate('navigator.userAgent')}")
            print(
                f"Font loaded; source and intercepted copy exact; calt on/off changed rendering. "
                f"Calt-off width {plain_width:.2f}px = {plain_units} nominal hmtx units; "
                f"original width {original_width:.2f}px = {original_units} shaped hmtx units "
                f"({expected_original_width:.2f}px expected); edited width {edited_width:.2f}px "
                f"= {edited_units} shaped hmtx units ({expected_edited_width:.2f}px expected)."
            )
            print("Same-length F-to-E edit reshaped; mobile has no horizontal page overflow.")
            if args.artifacts:
                print(f"Screenshots: {args.artifacts.resolve()}")
            if args.pdf:
                print(f"Print PDF: {(args.artifacts / 'glyphcpu-print.pdf').resolve()}")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
