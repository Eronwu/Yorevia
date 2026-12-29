#!/usr/bin/env python3
"""Face review on the real local server. Only generated icons and invented names."""
import argparse
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from PIL import Image, ImageDraw
from playwright.sync_api import expect, sync_playwright

from check_experience_browser import seed
from check_local_web_browser import web_process
from yorevia.vault import Vault


def icon_fixture(path,i):
    # Distinct artificial crops help check which items move between groups.
    palette=['#9bb7ad','#e2b587','#d5a096','#bec29a','#7595a3','#bea3b4']
    img=Image.new('RGB',(180,180),palette[i%6])
    draw=ImageDraw.Draw(img)
    skin=['#ebbd8e','#e7aa81','#be8969'][i%3]
    hair=['#454339','#533a30','#393535','#756053'][i%4]
    x=90+(i%5-2)*5
    draw.ellipse((x-58,12,x+58,158),hair)
    draw.ellipse((x-76,135,x+76,235),palette[(i+2)%6])
    draw.ellipse((x-45,36,x+45,143),skin)
    draw.pieslice((x-48,17,x+50,116),180,320 if i%2 else 342,hair)
    for dx in (-19,19):
        draw.ellipse((x+dx-3,83,x+dx+3,91),'#433832')
        if i%4==2:
            draw.ellipse((x+dx-15,73,x+dx+15,101),outline='#60433c',width=3)
    draw.arc((x-14,95,x+14,119),20,160,fill='#934e39',width=3)
    img.save(path)


def fixture(base):
    assets=seed(base)
    with closing(Vault(base/'YoreviaVault')) as v:
        v.save_draft('草稿','保持内容',person_ids=['b'])
        with v.db() as db:
            for i,key in enumerate('abcd'):
                icon_fixture(v.root/'faces'/f'{key}.jpg',i)
            for i in range(1,29):
                name=f'illus-{i:02}'
                icon_fixture(v.root/'faces'/f'{name}.jpg',i)
                db.execute("""INSERT INTO faces VALUES(?,?,'a','[]',X'00',?,1,?,0)""",
                           (name,assets[f'20210403_Lake-{i:02}'],f'{name}.jpg',int(i%4==0)))


def journey(browser,base,screenshots,errors):
    fixture(base)

    def new_page():
        page=browser.new_page(locale='zh-CN',viewport={'width':1420,'height':940},reduced_motion='reduce')
        page.on('pageerror',lambda exc:errors.append(str(exc)))
        page.on('request',lambda r:errors.append('External request') if urlsplit(r.url).hostname not in (None,'127.0.0.1') else None)
        page.set_default_timeout(10000)
        return page

    page=new_page()
    modal=page.locator('#modal')
    cards=modal.locator('[data-review-face]')
    undo=modal.locator('.review-status [data-undo]')

    def layout(label):
        for width in [1420,390,320,820]:
            page.set_viewport_size({'width':width,'height':940})
            assert page.evaluate("""['main','#modal','.correction-panel','.review-body'].every(s=>{
                const node=document.querySelector(s);return !node||node.scrollWidth<=node.clientWidth+1
            })"""),(label,width)
            if screenshots and width in (1420,390):
                page.wait_for_function("""() => Array.from(document.querySelectorAll('#modal img')).every(img=>{
                    const r=img.getBoundingClientRect(),m=document.querySelector('#modal').getBoundingClientRect();
                    return r.top>=m.bottom||r.bottom<=m.top||img.complete&&img.naturalWidth>0
                })""")
                page.screenshot(path=screenshots/f'{label}-{width}.png',animations='disabled')
        page.set_viewport_size({'width':1420,'height':940})

    def review(tab,url):
        tab.goto(url)
        tab.locator('.nav-main [data-view=people]').click()
        tab.locator('[data-action=review-faces][data-owner=a]').click()
        expect(tab.locator('[data-review-view=all]')).to_contain_text('31')

    with web_process(base/'profile') as url:
        review(page,url)
        expect(cards).to_have_count(24)
        modal.locator('[data-page="1"]').click()
        expect(cards).to_have_count(7)
        modal.locator('[data-page-all]').click()
        expect(modal.locator('[data-review-face][aria-pressed=true]')).to_have_count(7)
        modal.locator('[data-page="-1"]').click()
        expect(cards).to_have_count(24)
        expect(modal.locator('[data-review-face][aria-pressed=true]')).to_have_count(0)
        cards.first.click()
        cards.nth(2).click()
        layout('review')
        modal.locator('[data-original]').first.click()
        expect(modal.locator('.review-photo img')).to_have_class('loaded')
        expect(modal.locator('.review-photo')).to_contain_text('Panorama')
        modal.locator('[data-back]').click()
        expect(modal.locator('[data-review-face][aria-pressed=true]')).to_have_count(2)
        modal.locator('[data-correct=move]').click()
        layout('targets')
        modal.locator('#review-search').fill('许')
        expect(modal.locator('[data-target-person]')).to_have_count(1)
        modal.locator('[data-target-person=c]').click()
        modal.locator('[data-apply=move]').click()
        expect(modal.locator('[data-review-view=all]')).to_contain_text('29')
        undo.click()
        expect(modal.locator('[data-review-view=all]')).to_contain_text('31')
        modal.locator('[data-review-view=pending]').click()
        expect(modal.locator('[data-review-view=pending]')).to_have_attribute('aria-pressed','true')
        expect(cards).to_have_count(24)
        cards.first.focus()
        page.keyboard.press('Space')
        modal.locator('[data-correct=split]').click()
        modal.locator('[name=new-person]').fill('新人物 <测试>')
        modal.locator('[data-apply=split]').click()
        expect(modal.locator('[data-review-view=pending]')).to_contain_text('23')
        undo.click()
        expect(modal.locator('[data-review-view=pending]')).to_contain_text('24')
        cards.first.click()
        modal.locator('[data-correct=ignore]').click()
        modal.locator('[data-apply=ignore]').click()
        expect(modal.locator('[data-review-view=ignored]')).to_contain_text('1')
        modal.locator('[data-review-view=ignored]').click()
        expect(cards).to_have_count(1)
        expect(cards.locator('img')).to_have_class('loaded')
        cards.first.click()
        modal.locator('[data-correct=restore]').click()
        expect(modal.locator('[data-review-view=ignored]')).to_contain_text('0')
        expect(modal.locator('[data-review-view=confirmed]')).to_contain_text('8')
        modal.locator('[data-history]').click()
        expect(modal.locator('.review-history li')).to_have_count(2)
        layout('history')
        modal.locator('[data-undo]').first.click()
        expect(modal.locator('.review-history li')).to_have_count(1)
        modal.locator('[data-undo]').click()
        expect(modal.locator('.review-empty')).to_contain_text('还没有')
        modal.locator('[data-back]').click()
        modal.locator('[data-review-view=all]').click()
        expect(modal.locator('[data-review-view=all]')).to_have_attribute('aria-pressed','true')
        expect(cards).to_have_count(24)

        # Confirm in a second window. The now-stale selection may not overwrite it.
        other=new_page()
        review(other,url)
        cards.first.click()
        other.locator('[data-review-face]').first.click()
        other.locator('[data-correct=confirm]').click()
        expect(other.locator('[data-review-view=confirmed]')).to_contain_text('8')
        modal.locator('[data-correct=confirm]').click()
        expect(modal.locator('[role=alert]')).to_contain_text('已变化')
        modal.locator('[data-reload]').click()
        expect(modal.locator('[data-review-view=confirmed]')).to_contain_text('8')
        other.close()
        page.keyboard.press('Escape')
        page.locator('.center-profile').click()
        modal.locator('[data-profile-merge]').click()
        modal.locator('[data-target-person=b]').click()
        expect(modal.locator('.review-impact dd')).to_have_text(['2','1','1','1'])
        expect(modal.locator('.review-caution').first).to_contain_text('2 张照片')
        expect(modal.locator('.review-caution').last).to_contain_text('1 条关系')
        layout('merge')
        modal.locator('[data-apply=merge]').click()
        expect(modal.locator('[data-review-view=all]')).to_contain_text('33')
        expect(page.locator('.person-directory [data-person=b]')).to_have_count(0)
    with closing(Vault(base/'YoreviaVault')) as v:
        assert v.stories()[0]['person_ids']==['a']
        assert v.get_draft(v.list_drafts()[0]['draft_id'])['person_ids']==['a']
        assert len(v.graph()['relationships'])==1
    with web_process(base/'profile') as url:
        page.goto(url)
        page.locator('.nav-main [data-view=people]').click()
        page.locator('[data-action=correction-log]').click()
        expect(modal.locator('.review-history li')).to_have_count(2)
        modal.locator('[data-undo]').first.click()
        expect(modal.locator('.review-history li')).to_have_count(1)
        page.keyboard.press('Escape')
        page.locator('.sidebar [data-view=settings]').click()
        page.select_option('#app-language','en')
        page.locator('.nav-main [data-view=people]').click()
        page.locator('[data-action=review-faces]').click()
        expect(modal.locator('h2')).to_have_text('Review faces')
        expect(modal.locator('[data-review-view=all]')).to_contain_text('31')
        cards.first.click()
        layout('english-review')
        page.close()
    with closing(Vault(base/'YoreviaVault')) as v:
        assert set(v.stories()[0]['person_ids'])=={'a','b'}
        assert v.get_draft(v.list_drafts()[0]['draft_id'])['person_ids']==['b']
        assert len(v.graph()['relationships'])==2
        # A class picture with more people than the first strip or directory page.
        with v.db() as db:
            asset=db.execute("SELECT id FROM assets WHERE title='20210403_Lake-00'").fetchone()[0]
            for i in range(20):
                db.execute("INSERT INTO people(id,name,created_at) VALUES(?,?,'')",(f'p{i}',f'同学 {i:02}'))
                db.execute("INSERT INTO faces VALUES(?,?,?,'[]',X'00','a.jpg',1,0,0)",(f'f{i}',asset,f'p{i}'))
    with web_process(base/'profile') as url:
        page=new_page()
        page.goto(url)
        page.select_option('#filter-month','2021-04')
        page.locator('#search').fill('Lake-00')
        expect(page.locator('.memory-card')).to_have_count(1)
        page.locator('[data-action=all-companions]').click()
        modal=page.locator('#modal')
        expect(modal.locator('[data-person]')).to_have_count(18)
        expect(modal.locator('[role=status]')).to_contain_text('1 份资料 · 22 位同行者')
        for width in [1420,390,320,820]:
            page.set_viewport_size({'width':width,'height':940})
            assert modal.evaluate('m=>m.scrollWidth<=m.clientWidth+1')
        page.set_viewport_size({'width':1420,'height':940})
        modal.locator('[data-step="1"]').click()
        expect(modal.locator('[data-person]')).to_have_count(4)
        modal.locator('input').fill('陈知夏')
        expect(modal.locator('[role=status]')).to_contain_text('未找到人物')
        modal.locator('input').fill('同学 14')
        expect(modal.locator('[data-person]')).to_have_count(1)
        modal.locator('[data-person=p14]').click()
        modal.locator('[data-filter-person=p14]').click()
        expect(modal).to_be_hidden()
        expect(page.locator('#filter-month')).to_have_value('2021-04')
        expect(page.locator('#search')).to_have_value('Lake-00')
        expect(page.locator('.filter-caption .chip')).to_contain_text('同学 14')
        page.close()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--chromium')
    parser.add_argument('--screenshots',type=Path)
    args=parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True,exist_ok=True)
    errors=[]
    with TemporaryDirectory(prefix='yorevia-review-') as tmp, sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=args.chromium,chromium_sandbox=True)
        journey(browser,Path(tmp),args.screenshots,errors)
        browser.close()
    assert not errors,errors
    print('PASS: paged review, bulk move/split, ignore/restore, stale windows, merge impact, undo after restart.')


if __name__=='__main__':
    main()
