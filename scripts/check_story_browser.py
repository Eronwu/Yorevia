#!/usr/bin/env python3
"""Exercise story editing with a real loopback service and disposable vaults."""
from pathlib import Path
import argparse
import tempfile

from playwright.sync_api import expect, sync_playwright
from check_local_web_browser import web_process


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--chromium')
    parser.add_argument('--screenshots', type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    errors = []
    with tempfile.TemporaryDirectory(prefix='yorevia-drafts-') as tmp, sync_playwright() as pw:
        base = Path(tmp)
        profile, vault, source = base/'profile', base/'vault', base/'originals'
        vault.mkdir()
        source.mkdir()
        (source/'20140601.txt').write_text('Synthetic note', encoding='utf8')
        browser = pw.chromium.launch(executable_path=args.chromium, chromium_sandbox=True)
        context = browser.new_context(locale='zh-CN', viewport={'width':1280, 'height':920})
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.set_default_timeout(5000)
        title = page.locator('#modal [name=title]')
        body = page.locator('#modal [name=body]')
        date = page.locator('#modal [name=date]')
        save = page.locator('#modal button[type=submit]')
        close = page.locator('#modal [data-action=close-modal]')
        keep = page.locator('[data-keep-draft]')
        discard = page.locator('[data-discard-draft]')
        resume = page.locator('[data-resume-draft]').first
        stored = page.locator('[data-draft-state=saved]')
        write = page.locator('[data-action=write-story]')
        text = '等下一班船。\n海边留下了两排脚印。\n<em>原文</em>'

        def capture(name):
            if args.screenshots:
                page.screenshot(path=args.screenshots/f'{name}.png', animations='disabled')

        with web_process(profile, vault=vault, source=source) as url:
            page.goto(url)
            create = page.locator('[data-action=open-vault]')
            with page.expect_response(lambda r: r.url.endswith('/api') and r.request.post_data_json['method']=='local.pick'):
                create.click()
            create.click()
            write.click()
            body.fill(text)
            page.keyboard.press('Escape')
            expect(keep).to_be_visible()
            capture('close')
            page.locator('[data-continue-editing]').click()
            expect(body).to_have_value(text)
            close.click()
            keep.click()
            expect(resume).to_be_visible()
            resume.click()
            expect(body).to_have_value(text)
            expect(title).to_have_value('')
            date.fill('2014-06-01')
            title.fill('渡口的夏天')
            expect(stored).to_be_visible()
            capture('editing')
            page.reload()
            resume.click()
            expect(title).to_have_value('渡口的夏天')
            expect(body).to_have_value(text)
            expect(date).to_have_value('2014-06-01')
            # Closing via the backdrop uses the same guard as Esc and the X.
            page.mouse.click(5, 5)
            keep.click()
            expect(resume).to_be_visible()
            assert not page.evaluate("Object.keys(localStorage).some(k => k !== 'yorevia.language') || sessionStorage.length")
            port = int(url.rsplit(':', 1)[1])

        with web_process(profile, port=port, source=source) as url:
            page.goto(url)
            resume.click()
            expect(body).to_have_value(text)
            expect(date).to_have_value('2014-06-01')
            # A simulated full disk must never remove text or report a successful save.
            def reject_write(route):
                if route.request.post_data_json['method'] in ('story.save','draft.save'):
                    route.fulfill(status=400, json={'error':{'message':'Disk full'}})
                else:
                    route.continue_()
            page.route('**/api', reject_write)
            body.fill(text + '🌊')
            expect(page.locator('[data-draft-state=error]')).to_contain_text('Disk full')
            close.click()
            keep.click()
            expect(body).to_be_visible()
            expect(body).to_have_value(text + '🌊')
            save.click()
            expect(page.locator('[data-editor-error]')).to_contain_text('Disk full')
            expect(body).to_have_value(text + '🌊')
            page.unroute('**/api', reject_write)
            save.click()
            expect(page.locator('#modal')).to_be_hidden()
            page.locator('.nav-main [data-view=stories]').click()
            expect(page.locator('.story-card')).to_have_count(1)
            expect(resume).to_have_count(0)
            # Edits are a separate revision until the user explicitly saves.
            page.locator('.story-card').click()
            body.fill('临时续写')
            page.keyboard.press('Escape')
            keep.click()
            expect(resume).to_be_visible()
            expect(page.locator('.story-card')).to_contain_text('等下一班船')
            capture('drafts')
            resume.click()
            expect(body).to_have_value('临时续写')
            close.click()
            discard.click()
            expect(page.locator('#modal')).to_be_hidden()
            expect(resume).to_have_count(0)
            page.locator('.story-card').click()
            expect(body).to_have_value(text + '🌊')
            body.fill('这是保留的续写')
            expect(stored).to_be_visible()
            page.reload()
            resume.click()
            save.click()
            expect(page.locator('#modal')).to_be_hidden()
            page.locator('.nav-main [data-view=stories]').click()
            expect(page.locator('.story-card')).to_have_count(1)
            expect(page.locator('.story-card')).to_contain_text('这是保留的续写')
            expect(resume).to_have_count(0)
            # Linked assets survive draft recovery.
            page.locator('.nav-main [data-view=timeline]').click()
            page.locator('[data-action=add-source]').first.click()
            page.locator('#modal [data-action=local-source]').click()
            page.locator('.memory-card').wait_for()
            expect(page.locator('.people-invitation')).to_have_count(0)
            page.locator('.memory-card').click()
            page.locator('[data-write-for]').click()
            title.fill('一封旧信')
            expect(stored).to_be_visible()
            page.reload()
            resume.click()
            save.click()
            expect(page.locator('#modal')).to_be_hidden()
            page.locator('.memory-card').click()
            expect(page.locator('.detail-stories')).to_contain_text('一封旧信')
            close.click()
            # Independent editors on an existing story can retain both versions.
            other = context.new_page()
            other.on('pageerror', lambda error: errors.append(str(error)))
            other.set_default_timeout(5000)
            other.goto(url)
            for tab in (page, other):
                tab.locator('.nav-main [data-view=stories]').click()
                tab.locator('.story-card').filter(has_text='渡口的夏天').click()
            body.fill('窗口一')
            other.locator('#modal textarea').fill('窗口二')
            expect(other.locator('[data-draft-state=saved]')).to_be_visible()
            save.click()
            expect(page.locator('#modal')).to_be_hidden()
            other.locator('#modal [type=submit]').click()
            expect(other.locator('[data-editor-error]')).to_contain_text('故事已在其他窗口更新')
            other.locator('[data-save-copy]').click()
            expect(other.locator('#modal')).to_be_hidden()
            expect(other.locator('.story-card')).to_have_count(3)
            for text_fragment in ('窗口一', '窗口二'):
                expect(other.locator('.story-list')).to_contain_text(text_fragment)
            # Concurrent edits of one draft must not allow the old tab to
            # overwrite or discard a more recent autosave.
            write.click()
            title.fill('旧草稿')
            close.click()
            keep.click()
            expect(resume).to_be_visible()
            other.reload()
            other.locator('[data-resume-draft]').first.click()
            resume.click()
            body.fill('修改一')
            expect(stored).to_be_visible()
            other.locator('#modal textarea').fill('修改二')
            expect(other.locator('[data-draft-state=error]')).to_contain_text('草稿已变更')
            other.locator('[data-save-copy]').click()
            expect(other.locator('#modal')).to_be_hidden()
            close.click()
            keep.click()
            page.reload()
            resume.click()
            expect(body).to_have_value('修改一')
            other.reload()
            other.locator('[data-resume-draft]').first.click()
            close.click()
            discard.click()
            expect(page.locator('#modal')).to_be_hidden()
            other.locator('[data-save-draft]').click()
            expect(other.locator('[data-editor-error]')).to_contain_text('草稿已变更')
            expect(other.locator('#modal textarea')).to_have_value('修改一')
            other.locator('[data-save-draft]').click()
            expect(other.locator('#modal')).to_be_hidden()
            expect(other.locator('[data-resume-draft]')).to_have_count(1)
            other.close()
            # Reload before the regular autosave timer. Chromium may show its
            # native beforeunload warning. The small pending write should survive.
            page.reload()
            resume.click()
            page.on('dialog', lambda dialog: dialog.accept())
            body.fill('刷新前一刻的文字')
            page.reload()
            resume.click()
            expect(body).to_have_value('刷新前一刻的文字')
            assert not errors, errors
        browser.close()
    print('PASS: Esc, X, backdrop, reload, process restart, save failures, discard, linked drafts and two-tab conflicts.')


if __name__ == '__main__':
    main()
