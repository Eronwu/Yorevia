#!/usr/bin/env python3
"""Keyboard, responsive layout and onboarding checks (no live photos or accounts)."""
import argparse
from pathlib import Path
import tempfile

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from check_local_web_browser import web_process


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--chromium')
    parser.add_argument('--screenshots', type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    problems = []
    with tempfile.TemporaryDirectory(prefix='yorevia-layout-') as tmp, sync_playwright() as pw:
        base = Path(tmp)
        browser = pw.chromium.launch(executable_path=args.chromium, chromium_sandbox=True)
        for locale, names in [
            ('zh-CN', ['人生长廊','同行的人','故事手记','资料与隐私']),
            ('en-US', ['Timeline','People','Stories','Data & Privacy'])
        ]:
            parent = base / locale
            source = parent/'source'
            source.mkdir(parents=True)
            Image.new('RGB', (240,160), (80,110,60)).save(source/'20240512.jpg')
            page = browser.new_page(locale=locale)
            page.set_default_timeout(6000)
            page.on('pageerror', lambda e: problems.append(str(e)))

            def check(view):
                for w in (1420,1024,820,390,320):
                    page.set_viewport_size({'width':w, 'height':844 if w<=390 else 960})
                    overflow = page.evaluate("""() => [...document.querySelectorAll('html,main,dialog[open],.sidebar,.topbar,.first-import,.welcome')]
                        .filter(el => el.scrollWidth > el.clientWidth + 1)
                        .map(el => [el.tagName, el.className, el.clientWidth, el.scrollWidth])""")
                    if overflow:
                        problems.append((locale,view,w,overflow))
                    if view == 'welcome' and w > 820:
                        heading = page.locator('.welcome h1').bounding_box()
                        art = page.locator('.paper-card').first.bounding_box()
                        if heading['x'] + heading['width'] > art['x']:
                            problems.append((locale,view,w,'title overlaps artwork'))
                    if view != 'welcome':
                        for name in names:
                            expect(page.locator('.sidebar').get_by_role('button',name=name,exact=True)).to_be_visible()
                        expect(page.locator('.sidebar [aria-current=page]')).to_have_count(1)
                    if args.screenshots and w in (1420,1024,390):
                        page.screenshot(path=args.screenshots/f'{locale}-{view}-{w}.png', animations='disabled')
                page.set_viewport_size({'width':390,'height':844})

            with web_process(parent/'profile', vault=parent, source=source) as url:
                page.goto(url)
                page.locator('#vault-guide').wait_for()
                check('welcome')
                create = page.locator('[data-action=open-vault]')
                with page.expect_response(lambda r: r.url.endswith('/api') and r.request.post_data_json['method']=='local.pick'):
                    create.click()
                create.click()
                page.locator('.first-import').wait_for()
                check('empty')
                page.locator('[data-action=add-source]').first.click()
                page.locator('.source-choice').first.wait_for()
                check('source')
                page.keyboard.press('Escape')
                page.locator('.first-import [data-action=local-source]').click()
                page.locator('.memory-card').wait_for()
                expect(page.locator('.people-invitation')).to_be_visible()
                check('timeline')
                page.locator('[data-action=write-story]').click()
                page.locator('#modal textarea').fill('Synthetic draft')
                check('editor')
                page.keyboard.press('Escape')
                page.locator('[data-continue-editing]').wait_for()
                check('confirm')
                page.locator('[data-discard-draft]').click()
                expect(page.locator('#modal')).to_be_hidden()
                for name,view in zip(names[1:]+names[:1],['people','stories','settings','timeline']):
                    button = page.locator('.sidebar').get_by_role('button',name=name,exact=True)
                    button.focus()
                    page.keyboard.press('Enter')
                    expect(button).to_have_attribute('aria-current','page')
                    expect(button).to_be_focused()
                    check(view)
                page.close()
        browser.close()
    assert not problems, problems
    print('PASS: first folder, keyboard focus, current page and accessible names in both languages at 320, 390, 820, 1024 and 1420px.')


if __name__ == '__main__':
    main()
