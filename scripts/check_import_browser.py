#!/usr/bin/env python3
"""Recover a real import after a reload and process restart. Synthetic JPEGs only."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
from urllib.parse import urlsplit

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from check_experience_browser import Vault
from check_local_web_browser import web_process
from local_web_settings import LocalWebSettings


def run(browser,base,screenshots):
    profile=base/'profile'
    source=base/'旅行相册'
    source.mkdir()
    for i in range(1200):
        folder=source/str(2010+i%15)
        folder.mkdir(exist_ok=True)
        Image.new('RGB',(240,160),(45+i%170,113+i%99,121+i%74)).save(
            folder/f'{folder.name}0601_Park-{i:04}.jpg',comment=str(i).encode())
    with closing(Vault(base/'YoreviaVault')) as v:
        LocalWebSettings(profile).remember(str(v.root))

    errors=[]
    page=browser.new_page(locale='zh-CN',viewport={'width':1420,'height':940},reduced_motion='reduce')
    page.on('pageerror',lambda exc:errors.append(str(exc)))
    page.on('request',lambda r:errors.append('External request') if urlsplit(r.url).hostname not in (None,'127.0.0.1') else None)
    page.set_default_timeout(15000)
    notice=page.locator('.resume-notice')
    dialog=page.locator('#modal')
    progress=page.locator('.job')

    def layout(label):
        for width in [1420,390,320,820]:
            page.set_viewport_size({'width':width,'height':940})
            assert page.evaluate("""['main','.import-summary','#modal[open]'].every(s=>{
                const node=document.querySelector(s);return !node||node.scrollWidth<=node.clientWidth+1
            })"""),(label,width)
            if screenshots and width in (1420,390):
                page.screenshot(path=screenshots/f'{label}-{width}.png',animations='disabled')
        page.set_viewport_size({'width':1420,'height':940})

    with web_process(profile,source=source,hold_scan_at=80) as url:
        page.goto(url)
        page.locator('.first-import [data-action=local-source]').click()
        expect(progress).to_contain_text('已检查 80 份')
        assert progress.locator('progress').get_attribute('value') is None
        page.reload()
        expect(progress).to_contain_text('已检查 80 份')
        progress.locator('[data-action=cancel-job]').click()
        expect(notice).to_contain_text('上次已检查 80 份')
        expect(progress).to_have_count(0)
        notice.locator('[data-action=scan-report]').click()
        expect(dialog.locator('.report-metrics dd')).to_have_text(['80','80','0','0','0','0'])
        expect(dialog).to_contain_text('已取消')
        page.keyboard.press('Escape')
        notice.locator('[data-action=dismiss-scan]').click()
        expect(notice).to_have_count(0)

    with closing(Vault(base/'YoreviaVault')) as v:
        assert v.summary()['assets']==80
        sid=v.summary()['sources'][0]['id']
        assert v.scan_report(sid)['status']=='cancelled'
    # Add duplicate content in a separate folder to prove asset identities survive.
    copy=source/'重复的照片.jpg'
    copy.write_bytes(next(source.rglob('*Park*.jpg')).read_bytes())
    with web_process(profile,source=source) as url:
        page.goto(url)
        expect(notice).to_contain_text('旅行相册')
        layout('resume')
        notice.locator('[data-scan]').click()
        expect(page.locator('.import-summary')).to_contain_text('新增 1120 份',timeout=30000)
        expect(notice).to_have_count(0)
        page.locator('.import-summary [data-action=scan-report]').click()
        expect(dialog.locator('.report-metrics dd')).to_have_text(['1,201','1,120','80','1','0','0'])
        layout('import')
        page.keyboard.press('Escape')
        page.locator('.sidebar [data-view=settings]').click()
        broken=source/'未复制完成.jpg'
        broken.write_bytes(b'broken test fixture')
        page.locator('.source-row [data-scan]').click()
        expect(page.locator('#toast')).to_contain_text('1 项需检查')
        page.locator('.source-row [data-action=scan-report]').click()
        expect(dialog).to_contain_text('未复制完成.jpg')
        expect(dialog.locator('.report-metrics dd')).to_have_text(['1,202','0','1,201','0','0','1'])
        broken.unlink()
        page.keyboard.press('Escape')

    with web_process(profile,source=source,hold_scan_at=80) as url:
        page.goto(url)
        page.locator('.sidebar [data-view=settings]').click()
        page.locator('.source-row [data-verify]').click()
        expect(progress).to_contain_text('已检查 80 份')
        progress.locator('[data-action=cancel-job]').click()
        expect(page.locator('.source-status')).to_contain_text('已取消')
        page.locator('.nav-main [data-view=timeline]').click()
        expect(notice.locator('[data-verify]')).to_have_text('重新校验全部')
    with web_process(profile,source=source) as url:
        page.goto(url)
        notice.locator('[data-verify]').click()
        expect(page.locator('.import-summary')).to_contain_text('新增 0 份')
        page.locator('.import-summary [data-action=scan-report]').click()
        expect(dialog.locator('.report-metrics dd')).to_have_text(['1,201','0','0','1,201','0','0'])
        page.close()
    with closing(Vault(base/'YoreviaVault')) as v:
        assert v.summary()['assets']==1200
        assert v.scan_report(sid)['force'] and v.scan_report(sid)['status']=='done'
        with v.db() as db:
            assert db.execute('SELECT count(*) FROM locations WHERE available=1').fetchone()[0]==1201
            assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    assert not errors,errors


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--chromium')
    parser.add_argument('--screenshots',type=Path)
    args=parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix='yorevia-import-ui-') as tmp, sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=args.chromium,chromium_sandbox=True)
        run(browser,Path(tmp),args.screenshots)
        browser.close()
    print('PASS: 1200 distinct photos, reload, cancellation, restart, resume, duplicate, bad image and full recheck.')


if __name__=='__main__':
    main()
