#!/usr/bin/env python3
"""v0.2 journeys on real loopback HTTP, SQLite, synthetic photos and fictional people only."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import tempfile
from urllib.parse import urlsplit

from PIL import Image, ImageDraw
from playwright.sync_api import expect, sync_playwright

from check_local_web_browser import ROOT, web_process
from local_web_settings import LocalWebSettings

sys.path.insert(0, str(ROOT / 'engine'))
from yorevia.vault import Vault


def seed(base: Path):
    folder = base / '原始资料'
    folder.mkdir()
    for i in range(65):
        Image.new('RGB', (160, 100), (80+i, 125, 130)).save(folder/f'20210403_Lake-{i:02}.png')
    large = Image.new('RGB', (3200, 1600), '#91adac')
    brush = ImageDraw.Draw(large)
    brush.ellipse((1900, 300, 2250, 650), fill='#f2d3aa')
    brush.polygon([(0, 1200), (1100, 400), (1800, 980), (3200, 630), (3200, 1600), (0, 1600)], fill='#385d56')
    large.save(folder/'20210505_Panorama.jpg')
    Image.new('RGB', (120, 200), '#aa956f').save(folder/'20100301_Station.png')
    Image.new('RGB', (240, 160), '#b6c3bf').save(folder/'Undated.png')
    (folder/'20200405_Letter.txt').write_text('回家的车票 100% <script>untrusted</script>', encoding='utf-8')
    vault = Vault(base / 'YoreviaVault')
    try:
        sid = vault.add_source(str(folder))['id']
        assert vault.scan(sid, lambda *_: None, lambda: False)['added'] == 69
        with vault.db() as db:
            assets = {r['title']: r['id'] for r in db.execute('SELECT id,title FROM assets')}
            for key, name, color in [('a','林遥','#dbb586'), ('b','陈知夏','#7b9d79'),
                                     ('c','许南','#7394a5'), ('d','苏禾','#be9879')]:
                db.execute("INSERT INTO people(id,name,created_at) VALUES(?,?,'')", (key,name))
                Image.new('RGB', (90,90), color).save(vault.root/'faces'/f'{key}.jpg')
            for title, keys in [('20210505_Panorama','abc'), ('20100301_Station','ab'),
                                ('20210403_Lake-00','ac'), ('Undated','d')]:
                for key in keys:
                    db.execute("""INSERT INTO faces(id,asset_id,person_id,box,embedding,thumb,confidence)
                                  VALUES(?,?,?,'[]',X'00',?,1)""",
                               (title+key,assets[title],key,f'{key}.jpg'))
        vault.add_relationship('a','b','老同学','2010-01-01','2012-06-30')
        vault.add_relationship('a','d','邻居')
        vault.save_story('车站的风','黄昏的站台',happened_at='2010-03-01',
                         asset_ids=[assets['20100301_Station']], person_ids=['a','b'])
        LocalWebSettings(base/'profile').remember(str(vault.root))
    finally:
        vault.close()
    return assets


def timeline_and_viewer(page, assets):
    cards = page.locator('.memory-card')
    dialog = page.locator('#modal')
    position = dialog.locator('.viewer-nav span')
    expect(cards).to_have_count(60)
    expect(page.locator('[data-month="2021-04"] .month-label small')).to_contain_text('65')
    # A month and a story beyond the end of page 1 are still discoverable.
    page.select_option('#filter-month','2010-03')
    expect(cards).to_have_count(1)
    expect(cards).to_contain_text('Station')
    page.select_option('#filter-linked','unlinked')
    expect(page.locator('.empty')).to_be_visible()
    page.locator('[data-action=reset-filters]').click()
    expect(cards).to_have_count(60)
    page.locator('#search').fill('黄昏')
    expect(cards).to_have_count(1)
    expect(cards).to_contain_text('Station')
    page.locator('#search').fill('100%')
    expect(cards).to_contain_text('<script>untrusted</script>')
    expect(cards.locator('script')).to_have_count(0)
    page.locator('#search').fill('')
    expect(cards).to_have_count(60)
    page.select_option('#filter-order','oldest')
    expect(cards.first).to_contain_text('Station')
    page.select_option('#filter-kind','photo')
    expect(page.locator('.filter-caption')).to_contain_text('68')
    cards.nth(59).click()
    expect(position).to_have_text('60 / 68')
    page.keyboard.press('ArrowRight')
    expect(position).to_have_text('61 / 68')
    expect(cards).to_have_count(68)
    page.keyboard.press('ArrowLeft')
    expect(position).to_have_text('60 / 68')
    dialog.locator('[data-viewer=next]').click()
    expect(position).to_have_text('61 / 68')
    page.keyboard.press('Escape')
    expect(cards.nth(60)).to_be_focused()
    expect(cards.nth(60)).to_be_in_viewport()
    cards.last.click()
    expect(position).to_have_text('68 / 68')
    expect(dialog.locator('[data-viewer=next]')).to_be_disabled()
    page.keyboard.press('ArrowRight')
    expect(position).to_have_text('68 / 68')
    dialog.locator('.viewer-date summary').click()
    dialog.locator('#corrected-date').focus()
    page.keyboard.press('ArrowLeft')
    expect(position).to_have_text('68 / 68')
    page.keyboard.press('Escape')
    page.locator('[data-action=reset-filters]').click()
    expect(cards.first).to_contain_text('Panorama')
    cards.first.click()
    photo = dialog.locator('.detail-photo')
    expect(photo).to_have_js_property('naturalWidth', 1280)
    expect(dialog.locator('[data-viewer=prev]')).to_be_disabled()
    dialog.locator('[data-zoom=in]').click()
    expect(photo).to_have_js_property('naturalWidth', 2560)
    page.keyboard.press('=')
    expect(dialog.locator('[data-zoom=reset]')).to_have_text('200%')
    box = dialog.locator('.viewer-stage').bounding_box()
    x,y = box['x']+box['width']/2, box['y']+box['height']/2
    page.mouse.move(x,y)
    page.mouse.down()
    page.mouse.move(x-94,y,steps=4)
    page.mouse.up()
    assert '-94px' in photo.evaluate('(img) => img.style.transform')
    page.keyboard.press('0')
    expect(dialog.locator('[data-zoom=reset]')).to_have_text('100%')
    page.mouse.move(x,y)
    page.mouse.down()
    page.mouse.move(x-100,y,steps=4)
    page.mouse.up()
    expect(position).to_have_text('2 / 69')
    dialog.locator('[data-film="0"]').click()
    expect(position).to_have_text('1 / 69')
    dialog.locator('[data-viewer=info]').click()
    expect(dialog.locator('.viewer-info')).to_be_hidden()
    page.keyboard.press('Escape')
    expect(dialog).to_be_hidden()
    # Closing while the detail RPC is in flight must not reopen a stale dialog.
    held = []
    def intercept(route):
        body = route.request.post_data_json
        if body['method']=='asset.detail' and body['params']['asset_id']==assets['20210505_Panorama']:
            held.append(route)
        else:
            route.continue_()
    page.route('**/api', intercept)
    cards.first.click()
    expect(dialog.locator('.asset-detail[aria-busy=true]')).to_be_visible()
    page.keyboard.press('Escape')
    cards.nth(1).click()
    expect(dialog.locator('#modal-title')).to_contain_text('Lake-')
    assert len(held)==1
    with page.expect_response(lambda r: r.url.endswith('/api') and
                              r.request.post_data_json['method']=='asset.detail'):
        held[0].continue_()
    page.unroute('**/api', intercept)
    expect(dialog.locator('#modal-title')).to_contain_text('Lake-')
    page.keyboard.press('Escape')


def graph_walk(page):
    graph = page.locator('.graph-explorer')
    page.locator('.nav-main [data-view=people]').click()
    expect(graph).to_be_visible()
    expect(page.locator('#graph-center')).to_have_value('a')
    expect(graph.locator('[data-peer]')).to_have_count(3)
    expect(graph.locator('.manual-line')).to_have_count(2)
    expect(graph.locator('.shared-line')).to_have_count(2)
    expect(graph.locator('[data-companion=b]')).to_contain_text('2')
    graph.locator('[data-layer=manual]').click()
    expect(graph.locator('[data-peer]')).to_have_count(2)
    expect(graph.locator('.shared-line')).to_have_count(0)
    expect(graph.locator('[data-companion]')).to_have_count(0)
    graph.locator('[data-layer=shared]').click()
    expect(graph.locator('[data-revise]')).to_have_count(0)
    graph.locator('[data-layer=all]').click()
    graph.locator('.orbit-person[data-graph-focus=b]').focus()
    page.keyboard.press('Enter')
    expect(page.locator('#graph-center')).to_have_value('b')
    expect(graph.locator('.central')).to_be_focused()
    graph.locator('#find-person').fill('林遥')
    expect(graph.locator('.person-directory button:visible')).to_have_count(1)
    graph.locator('.person-directory button:visible').click()
    expect(page.locator('#graph-center')).to_have_value('a')
    page.locator('[data-year="2021"]').click()
    expect(graph.locator('.manual-line')).to_have_count(0)
    expect(graph.locator('[data-companion=b]')).to_contain_text('1')
    graph.locator('[data-companion=b]').click()
    expect(page.locator('.memory-card')).to_have_count(1)
    expect(page.locator('.memory-card')).to_contain_text('Panorama')
    expect(page.locator('.filter-caption .chip')).to_contain_text('林遥 × 陈知夏')
    page.locator('[data-action=reset-filters]').click()
    expect(page.locator('.memory-card')).to_have_count(60)
    page.locator('.nav-main [data-view=people]').click()
    graph.locator('[data-relate=a]').click()
    form = page.locator('#modal form')
    form.locator('[name=b]').select_option('c')
    form.locator('[name=label]').fill('旅行伙伴 <i>测试</i>')
    form.locator('[name=start]').fill('2021-06-01')
    form.locator('[name=end]').fill('2015-04-12')
    form.locator('[type=submit]').click()
    expect(form.locator('[role=alert]')).to_be_visible()
    form.locator('[name=end]').fill('')
    form.locator('[type=submit]').click()
    label = graph.locator('[data-peer=c] .manual-label')
    expect(label).to_contain_text('旅行伙伴 <i>测试</i>')
    expect(label.locator('i')).to_have_count(0)
    label.locator('[data-revise]').click()
    form.locator('[name=label]').fill('摄影社')
    form.locator('[type=submit]').click()
    expect(label).to_contain_text('摄影社')
    label.locator('[data-revise]').click()
    page.once('dialog', lambda dialog: dialog.dismiss())
    form.locator('[data-remove-link]').click()
    expect(form).to_be_visible()
    page.once('dialog', lambda dialog: dialog.accept())
    form.locator('[data-remove-link]').click()
    expect(label).to_have_count(0)
    expect(graph.locator('[data-companion=c]')).to_contain_text('2')
    graph.locator('[data-companion=b]').click()
    expect(page.locator('.memory-card')).to_have_count(2)
    expect(page.locator('[data-month="2010-03"]')).to_be_visible()
    expect(page.locator('[data-month="2021-05"]')).to_be_visible()
    page.locator('[data-action=reset-filters]').click()
    expect(page.locator('.memory-card')).to_have_count(60)



def story_walk(page, assets, screenshots):
    dialog = page.locator('#modal')
    editor = dialog.locator('.story-editor')
    selected = editor.locator('[data-story-links] .selected-link')
    picker = editor.locator('[data-picker-results]')
    query = editor.locator('#asset-search')
    stored = editor.locator('[data-draft-state=saved]')
    # A query alone is not a draft, even with Enter pressed.
    page.locator('[data-action=write-story]').click()
    editor.locator('[data-pick-assets]').click()
    query.fill('Station')
    query.press('Enter')
    expect(picker.locator('[data-pick]')).to_have_count(1)
    expect(editor.locator('[data-draft-state]')).to_have_attribute('data-draft-state', 'idle')
    page.keyboard.press('Escape')
    expect(dialog).to_be_hidden()
    expect(page.locator('[data-resume-draft]')).to_have_count(0)
    page.locator('[data-year="2021"]').click()
    expect(page.locator('.filter-caption')).to_contain_text('66')
    page.locator('.memory-card').first.click()
    dialog.locator('[data-write-for]').click()
    expect(selected).to_contain_text('Panorama')
    editor.locator('[data-pick-assets]').click()
    expect(picker.locator('[data-pick]')).to_have_count(6)
    editor.locator('[data-picker-next]').click()
    expect(editor.locator('[data-picker-count]')).to_contain_text('7 – 12')
    editor.locator('[data-picker-prev]').click()
    expect(editor.locator('[data-picker-count]')).to_contain_text('1 – 6')
    query.fill('Station')
    picker.locator('[data-pick]').filter(has_text='Station').click()
    expect(stored).to_be_visible()
    query.fill('回家的车票')
    picker.locator('[data-pick]').filter(has_text='Letter').click()
    expect(selected).to_have_count(3)
    editor.locator('[data-pick-assets]').click()
    title = '风穿过站台 <script>故事</script>'
    body = '\n第二天的清晨，终于又看到了远山。\n\n<em>一路平安</em> 🌊'
    editor.locator('[name=title]').fill(title)
    editor.locator('[name=body]').fill(body)
    editor.locator('[name=date]').fill('2018-07-23')
    # Person D has no sightings in 2021. A year filter must not drop them.
    for person in ('a','d'):
        editor.locator(f'[name=person][value={person}]').check()
    expect(editor.locator('[data-length]')).to_contain_text(str(len(body)))
    expect(stored).to_be_visible()
    if screenshots:
        page.screenshot(path=screenshots/'editor.png',animations='disabled')
    editor.locator('[data-preview-story]').click()
    expect(editor.locator('.story-paper h3')).to_have_text(title)
    expect(editor.locator('.story-paper p')).to_have_text(body)
    expect(editor.locator('.story-paper script,.story-paper em')).to_have_count(0)
    editor.locator('[data-preview-story]').click()
    expect(editor.locator('[name=body]')).to_have_value(body)
    page.reload()
    page.locator('[data-resume-draft]').first.click()
    expect(selected).to_have_count(3)
    expect(editor.locator('[data-story-links]')).to_contain_text('Station')
    expect(editor.locator('[name=person]:checked')).to_have_count(2)
    expect(editor.locator('[name=body]')).to_have_value(body)
    editor.locator(f'[data-unlink="{assets["20200405_Letter"]}"]').click()
    expect(selected).to_have_count(2)
    editor.locator('[name=body]').press('Control+Enter')
    expect(dialog).to_be_hidden()
    expect(page.locator('[data-resume-draft]')).to_have_count(0)
    page.locator('.nav-main [data-view=stories]').click()
    cards = page.locator('.story-card')
    expect(cards).to_have_count(2)
    page.locator('[data-year="2018"]').click()
    expect(cards).to_have_count(1)
    expect(cards).to_contain_text(title)
    expect(cards.locator('.story-cover img')).to_have_js_property('naturalWidth',1280)
    page.locator('[data-year=all]').click()
    search = page.locator('#story-search')
    search.fill('苏禾')
    expect(cards).to_have_count(1)
    expect(cards).to_contain_text(title)
    search.fill('黄昏')
    expect(cards).to_contain_text('车站的风')
    search.fill('风穿过')
    cards.click()
    expect(selected).to_have_count(2)
    expect(editor.locator('[name=person][value=d]')).to_be_checked()
    expect(editor.locator('[name=body]')).to_have_value(body)
    editor.locator(f'[data-unlink="{assets["20100301_Station"]}"]').click()
    editor.locator('[name=person][value=a]').uncheck()
    editor.locator('button[type=submit]').click()
    expect(dialog).to_be_hidden()
    expect(cards).to_have_count(2)
    page.locator('.nav-main [data-view=timeline]').click()
    page.locator('#search').fill('第二天的清晨')
    expect(page.locator('.memory-card')).to_have_count(1)
    page.locator('.memory-card').click()
    dialog.locator('.detail-stories [data-story]').click()
    expect(selected).to_have_count(1)
    expect(selected).to_contain_text('Panorama')
    expect(editor.locator('[name=person]:checked')).to_have_count(1)
    page.keyboard.press('Escape')
    expect(dialog).to_be_hidden()
    assert not page.evaluate("Object.keys(localStorage).some(k=>k!=='yorevia.language')||sessionStorage.length")



def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--chromium')
    parser.add_argument('--screenshots',type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True,exist_ok=True)
    errors = []
    with tempfile.TemporaryDirectory(prefix='yorevia-journey-') as directory, sync_playwright() as pw:
        base = Path(directory)
        assets = seed(base)
        with web_process(base/'profile') as url:
            browser = pw.chromium.launch(executable_path=args.chromium,chromium_sandbox=False)
            page = browser.new_page(locale='zh-CN', viewport={'width':1350,'height':920})
            page.set_default_timeout(7000)
            page.on('pageerror', lambda exc: errors.append(str(exc)))
            page.on('request', lambda req: errors.append('External request') if
                    urlsplit(req.url).hostname not in (None,'127.0.0.1') else None)
            page.goto(url)
            timeline_and_viewer(page, assets)
            graph_walk(page)
            story_walk(page, assets, args.screenshots)
            browser.close()
    assert not errors, errors
    print('PASS: faceted search, viewer page boundaries, zoom, swipe, late detail responses, graph layers, year drill-down, label changes, searchable references, preview, draft recovery, linked edits and save shortcut.')


if __name__ == '__main__':
    main()
