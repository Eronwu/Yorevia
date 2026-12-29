#!/usr/bin/env python3
"""v0.2 journeys on real loopback HTTP, SQLite, synthetic photos and fictional people only."""
from __future__ import annotations

import argparse
import sqlite3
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
            db.executemany("INSERT INTO people(id,name,created_at) VALUES(?,?,'')",
                           [('long','Long' * 25),('empty',''),('utf','📷' * 48)])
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


def select_period(page):
    picker = page.locator('.period-panel')
    cards = page.locator('.memory-card')
    strip = page.locator('.period-people')
    expect(cards).to_have_count(60)
    page.locator('[data-action=pick-time]').click()
    picker.locator('[data-period-year="2021"]').click()
    picker.locator('[data-period-year="2020"]').click()
    expect(picker.locator('[name=start]')).to_have_value('2020-01-01')
    expect(picker.locator('[data-period-preview]')).to_contain_text('67 份资料')
    picker.locator('[name=end]').fill('2019-05-02')
    expect(picker.locator('[type=submit]')).to_be_disabled()
    picker.locator('[name=start]').fill('2021-04-03')
    picker.locator('[name=end]').fill('2021-04-03')
    expect(picker.locator('[data-period-preview]')).to_contain_text('65 份资料 · 2 位同行者')
    picker.locator('[type=submit]').click()
    expect(strip.locator('.person-mini')).to_have_count(2)
    expect(strip).to_contain_text('许南')
    expect(strip).not_to_contain_text('陈知夏')
    expect(page.locator('.filter-caption strong')).to_contain_text('65')
    page.locator('[data-action=load-more]').click()
    expect(cards).to_have_count(65)
    expect(strip.locator('.person-mini')).to_have_count(2)
    strip.locator('[data-view=people]').click()
    graph = page.locator('.graph-explorer')
    expect(graph.locator('[data-companion=c]')).to_contain_text('1')
    graph.locator('[data-companion=c]').click()
    expect(cards).to_have_count(1)
    expect(cards).to_contain_text('Lake-00')
    expect(page.locator('.period-name')).to_contain_text('2021.04.03')
    page.locator('[data-action=reset-filters]').click()
    expect(cards).to_have_count(60)
    page.select_option('#filter-month','2020-04')
    expect(cards).to_have_count(1)
    expect(strip.locator('.person-mini')).to_have_count(0)
    page.locator('[data-action=all-time]').click()
    expect(cards).to_have_count(60)
    page.locator('[data-action=pick-time]').click()
    picker.locator('[data-period-preset=unknown]').click()
    expect(picker.locator('[data-period-preview]')).to_contain_text('1 位同行者')
    page.keyboard.press('Escape')
    expect(picker).to_be_hidden()
    expect(cards).to_have_count(60)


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
    page.locator('[data-year="2021"]').click()
    expect(graph.locator('[data-companion=c]')).to_contain_text('2')
    # There are no sightings in 2020. Saving a link outside the current
    # selection must still surface it, with no fabricated photo count.
    label.locator('[data-revise]').click()
    form.locator('[name=start]').fill('2020-01-01')
    form.locator('[name=end]').fill('2020-12-31')
    form.locator('[type=submit]').click()
    expect(page.locator('[data-year=all]')).to_have_attribute('aria-pressed','true')
    expect(label).to_contain_text('2020-12-31')
    page.locator('[data-year="2020"]').click()
    expect(graph.locator('.shared-line')).to_have_count(0)
    expect(graph.locator('.manual-line')).to_have_count(1)
    expect(graph.locator('[data-peer=c]')).to_contain_text('当前范围内没有影像')
    expect(graph.locator('[data-companion]')).to_have_count(0)
    expect(graph.locator('.center-actions [data-filter-person]')).to_have_count(0)
    expect(label).to_contain_text('摄影社')
    page.locator('[data-year=all]').click()
    expect(graph.locator('[data-companion=c]')).to_contain_text('2')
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



def depth_and_dates(page):
    page.locator('[data-action=reset-filters]').click()
    cards = page.locator('.memory-card')
    dialog = page.locator('#modal')
    expect(cards).to_have_count(60)
    page.locator('[data-action=load-more]').click()
    expect(cards).to_have_count(69)
    cards.nth(63).click()
    dialog.locator('[data-write-for]').click()
    dialog.locator('[name=title]').fill('第二页记录')
    dialog.locator('[name=title]').press('Control+Enter')
    expect(dialog).to_be_hidden()
    expect(cards.nth(63)).to_be_focused()
    expect(cards.nth(63)).to_be_in_viewport()
    page.locator('[data-year=unknown]').click()
    expect(cards).to_have_count(1)
    cards.click()
    dialog.locator('.viewer-date summary').click()
    dialog.locator('#corrected-date').fill('2008-12-03')
    dialog.locator('[data-save-date]').click()
    expect(dialog.locator('.asset-meta')).to_contain_text('2008')
    page.keyboard.press('Escape')
    expect(page.locator('[data-year=unknown]')).to_have_count(0)
    expect(page.locator('[data-year=all]')).to_have_attribute('aria-pressed','true')
    page.locator('[data-year="2008"]').click()
    expect(cards).to_have_count(1)
    expect(cards).to_contain_text('Undated')


def narrow_walk(page, screenshots):
    def layout(view):
        for width in (320,390,820,1024,1420):
            page.set_viewport_size({'width':width,'height':844 if width<820 else 960})
            overflow = page.evaluate("""() => [...document.querySelectorAll(
                'html,main,dialog[open],.sidebar,.topbar,.story-editor,.editor-layout,.graph-explorer,.asset-detail,.viewer-body,.story-references,.connection-list,.timeline-tools,.story-index'
              )].filter(n => n.scrollWidth>n.clientWidth+1)
                .map(n=>[n.tagName,n.className,n.scrollWidth,n.clientWidth])""")
            assert not overflow,(view,width,overflow)
            if screenshots and width in (390,1420):
                page.screenshot(path=screenshots/f'{view}-{width}.png',animations='disabled')
        page.set_viewport_size({'width':390,'height':844})

    page.set_viewport_size({'width':390,'height':844})
    expect(page.locator('#mobile-year')).to_be_visible()
    layout('timeline')
    page.select_option('#mobile-year','2021')
    expect(page.locator('.filter-caption')).to_contain_text('66')
    page.locator('[data-action=toggle-filters]').click()
    page.select_option('#filter-month','2021-05')
    cards=page.locator('.memory-card')
    expect(cards).to_have_count(1)
    layout('filters')
    cards.click()
    dialog=page.locator('#modal')
    expect(dialog.locator('.detail-photo')).to_have_js_property('naturalWidth',1280)
    layout('photo')
    dialog.locator('[data-write-for]').click()
    expect(dialog.locator('.selected-link')).to_contain_text('Panorama')
    dialog.locator('[name=title]').fill('On the road')
    dialog.locator('[name=body]').fill('The ticket was still in my pocket when I got home.')
    dialog.locator('[data-pick-assets]').click()
    expect(dialog.locator('[data-pick]')).to_have_count(6)
    first = dialog.locator('[data-pick]').first.bounding_box()
    footer = dialog.locator('.editor-actions').bounding_box()
    assert first['y']+first['height'] <= footer['y'], 'The save bar obscured the first reference.'
    layout('picker')
    dialog.locator('#person-search').fill('苏禾')
    expect(dialog.locator('.person-checks label:visible')).to_have_count(1)
    dialog.locator('[name=person][value=d]').check()
    dialog.locator('#asset-search').fill('Station')
    dialog.locator('#asset-search').press('Escape')
    expect(dialog.locator('.draft-confirm')).to_be_visible()
    dialog.locator('[data-discard-draft]').click()
    expect(dialog).to_be_hidden()
    page.locator('.nav-main [data-view=people]').click()
    expect(page.locator('.graph-explorer')).to_be_visible()
    page.select_option('#mobile-year','all')
    expect(page.locator('.person-directory button')).to_have_count(7)
    layout('graph')
    page.select_option('#graph-center','long')
    expect(page.locator('.central')).to_contain_text('Long')
    layout('long-name')
    page.locator('.nav-main [data-view=stories]').click()
    expect(page.locator('.story-card')).to_have_count(3)
    layout('stories')
    page.select_option('#mobile-year','2018')
    expect(page.locator('.story-card')).to_have_count(1)
    page.locator('.story-card').click()
    expect(dialog.locator('.selected-link')).to_have_count(1)
    dialog.locator('[data-preview-story]').click()
    layout('reading')
    page.keyboard.press('Escape')



def switched_vault(browser, url, errors, other):
    """The same content and person IDs can exist in two independent vaults."""
    context = browser.new_context(locale='zh-CN',viewport={'width':1300,'height':935})
    context.set_default_timeout(7000)
    person, viewer, settings, switcher = [context.new_page() for _ in range(4)]
    for tab in context.pages:
        tab.on('pageerror', lambda exc: errors.append(str(exc)))
        tab.goto(url)
    person.locator('.person-mini[data-person=a]').click()
    form = person.locator('.person-form')
    form.locator('[name=name]').fill('旧页面的编辑')
    viewer.locator('.memory-card').filter(has_text='Panorama').click()
    viewer.locator('.viewer-date summary').click()
    viewer.locator('#corrected-date').fill('1990-03-04')
    for tab in (settings, switcher):
        tab.locator('.sidebar [data-view=settings]').click()
        expect(tab.locator('[data-action=open-vault]')).to_be_visible()
    # The injected picker first simulates Cancel, then a second independent vault.
    choose = switcher.locator('[data-action=open-vault]')
    with switcher.expect_response(lambda r: r.url.endswith('/api') and
                                   r.request.post_data_json['method']=='local.pick'):
        choose.click()
    choose.click()
    expect(switcher.locator('.memory-card')).to_have_count(60)
    form.locator('[type=submit]').click()
    expect(form.locator('[role=alert]')).to_contain_text('资料库已切换')
    expect(form.locator('[name=name]')).to_have_value('旧页面的编辑')
    viewer.locator('[data-save-date]').click()
    expect(viewer.locator('[data-viewer-error]')).to_contain_text('资料库已切换')
    for action, method in [('export', 'export'), ('erase-biometrics', 'biometrics.erase')]:
        if method=='biometrics.erase':
            settings.once('dialog', lambda dialog: dialog.accept())
        with settings.expect_response(lambda r: r.url.endswith('/api') and
                                       r.request.post_data_json['method']==method) as response:
            settings.locator(f'[data-action={action}]').click()
        assert '资料库已切换' in response.value.json()['error']['message']
    context.close()
    vault = other / 'YoreviaVault'
    assert not list((vault/'exports').glob('*.zip'))
    db = sqlite3.connect((vault/'vault.sqlite').as_uri()+'?mode=ro', uri=True)
    try:
        assert db.execute("SELECT name FROM people WHERE id='a'").fetchone()==('林遥',)
        assert db.execute("SELECT captured_at FROM assets WHERE title='20210505_Panorama'").fetchone()==('2021-05-05',)
        assert db.execute("SELECT count(*) FROM faces").fetchone()==(8,)
    finally:
        db.close()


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
        other = base / 'second'
        other.mkdir()
        seed(other)
        with web_process(base/'profile',vault=other) as url:
            browser = pw.chromium.launch(executable_path=args.chromium,chromium_sandbox=True)
            page = browser.new_page(locale='zh-CN', viewport={'width':1350,'height':920})
            page.set_default_timeout(7000)
            page.on('pageerror', lambda exc: errors.append(str(exc)))
            page.on('request', lambda req: errors.append('External request') if
                    urlsplit(req.url).hostname not in (None,'127.0.0.1') else None)
            page.goto(url)
            select_period(page)
            timeline_and_viewer(page, assets)
            graph_walk(page)
            story_walk(page, assets, args.screenshots)
            depth_and_dates(page)
            page.close()
            narrow = browser.new_page(locale='en-US',viewport={'width':390,'height':844},has_touch=True)
            narrow.on('pageerror', lambda exc: errors.append(str(exc)))
            narrow.set_default_timeout(7000)
            narrow.goto(url)
            narrow_walk(narrow, args.screenshots)
            narrow.close()
            switched_vault(browser, url, errors, other)
            browser.close()
    assert not errors, errors
    print('PASS: faceted search, viewer page boundaries, zoom, swipe, late detail responses, graph layers, year drill-down, label changes, searchable references, preview, draft recovery, linked edits, page position, date correction, narrow screens and isolation across vault switches.')


if __name__ == '__main__':
    main()
