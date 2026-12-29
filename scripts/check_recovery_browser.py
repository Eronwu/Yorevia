#!/usr/bin/env python3
"""Backup and recovery acceptance with temporary real vaults and synthetic folder selections."""
from pathlib import Path
from contextlib import closing
from tempfile import TemporaryDirectory
import argparse
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from check_experience_browser import seed
from check_local_web_browser import web_process
from local_web_settings import LocalWebSettings
from yorevia.vault import Vault


def journey(browser,base,include,screenshots,errors):
    base.mkdir()
    media=seed(base)
    pic=media['20210505_Panorama']
    with closing(Vault(base/'YoreviaVault')) as vault:
        vault.save_draft('旧库里的草稿','在这里继续写。',asset_ids=[pic],person_ids=['a'])
    storage=base/'备份 与 恢复'
    storage.mkdir()
    profile=base/'new-profile'
    page=browser.new_page(locale='zh-CN',viewport={'width':1420,'height':940})
    page.on('pageerror',lambda exc:errors.append(str(exc)))
    page.on('request',lambda r:errors.append('External request') if urlsplit(r.url).hostname not in (None,'127.0.0.1') else None)
    page.set_default_timeout(10000)
    dialog=page.locator('#modal')

    def layout(label):
        for w in [1420,390,320,820]:
            page.set_viewport_size({'width':w,'height':940})
            assert page.evaluate("""['main','#modal'].every(s=>{const node=document.querySelector(s);
                return !node||node.scrollWidth<=node.clientWidth+1})"""),(label,w)
            if screenshots and include and w in (1420,390):
                page.screenshot(path=screenshots/f'{label}-{w}.png')
        page.set_viewport_size({'width':1420,'height':940})

    with web_process(base/'profile',archive=storage) as url:
        page.goto(url)
        page.locator('.sidebar [data-view=settings]').click()
        page.locator('[data-action=new-backup]').click()
        expect(dialog.locator('.report-metrics dd')).to_have_text(['69','1','1','7','2','8'])
        checkbox=dialog.locator('[name=originals]')
        expect(checkbox).not_to_be_checked()
        if include:
            checkbox.check()
        layout('backup')
        dialog.locator('[data-action=save-backup]').click()
        expect(dialog.locator('#modal-title')).to_have_text('备份已创建并校验')
        expect(dialog).to_contain_text('资料库及本地原件' if include else '仅资料库')
        page.keyboard.press('Escape')
        page.reload()
        page.locator('.sidebar [data-view=settings]').click()
        page.locator('[data-action=last-backup]').click()
        expect(dialog.locator('#modal-title')).to_have_text('备份已创建并校验')
    # Neither the old drive nor a previously opened vault is required.
    missing=(base/'原始资料').rename(base/'另一块盘')
    (base/'YoreviaVault').rename(base/'offsite')
    with web_process(profile,source=missing,archive=storage) as url:
        page.goto(url)
        page.locator('.welcome [data-action=verify-backup]').click()
        expect(dialog.locator('#modal-title')).to_have_text('备份校验通过')
        layout('verify')
        page.keyboard.press('Escape')
        assert not list(storage.glob('Yorevia-Restored-*'))
        page.reload()
        page.locator('[data-action=last-backup]').click()
        dialog.locator('[data-action=restore-copy]').click()
        expect(dialog.locator('#modal-title')).to_have_text('恢复副本已就绪')
        layout('restore')
        assert not (profile/'settings.json').exists()
        dialog.locator('[data-action=open-restored]').click()
        expect(page.locator('.memory-card')).to_have_count(60)
        expect(page.locator('[data-resume-draft]').first).to_contain_text('旧库里的草稿')
        page.locator('[data-resume-draft]').first.click()
        expect(dialog.locator('[name=body]')).to_have_value('在这里继续写。')
        expect(dialog.locator('.selected-link')).to_contain_text('Panorama')
        expect(dialog.locator('[name=person][value=a]')).to_be_checked()
        dialog.locator('[name=body]').press('Control+Enter')
        expect(dialog).to_be_hidden()
        page.locator('.sidebar [data-view=settings]').click()
        if not include:
            page.locator('[data-action=reconnect-source]').click()
            expect(page.locator('.source-status')).to_contain_text('扫描完成')
            page.locator('[data-action=scan-report]').click()
            expect(dialog.locator('.report-metrics dd')).to_have_text(['69','0','0','69','0','0'])
            page.keyboard.press('Escape')
        else:
            expect(page.locator('.source-row .path')).to_contain_text('Originals')
        page.locator('.sidebar [data-view=stories]').click()
        expect(page.locator('.story-card')).to_have_count(2)
    with web_process(profile,archive=storage) as url:
        page.goto(url)
        expect(page.locator('.memory-card')).to_have_count(60)
        page.locator('.sidebar [data-view=stories]').click()
        expect(page.locator('.story-card')).to_have_count(2)
    copy=LocalWebSettings(profile).saved_vault()
    assert copy.is_relative_to(storage)
    with closing(Vault(copy)) as vault:
        assert vault.asset_path(pic).is_relative_to(copy.parent/'Originals' if include else missing)
        assert not vault.list_drafts()
    with closing(Vault(base/'offsite')) as original:
        assert len(original.list_drafts())==1 and len(original.stories())==1
    page.close()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--chromium')
    parser.add_argument('--screenshots',type=Path)
    args=parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True,exist_ok=True)
    errors=[]
    with TemporaryDirectory(prefix='yorevia-recovery-') as tmp, sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=args.chromium,chromium_sandbox=True)
        for include in (True,False):
            journey(browser,Path(tmp)/str(include),include,args.screenshots,errors)
        browser.close()
    assert not errors,errors
    print('PASS: both backup modes, verification, cancel, cold restore, separate copies, relink, linked draft, restart.')


if __name__=='__main__':
    main()
