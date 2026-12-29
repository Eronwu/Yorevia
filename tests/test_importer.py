"""Scan checkpoints, safe retries and bounded traversal. All input is synthetic."""
from pathlib import Path
import os
import sqlite3

import pytest
from PIL import Image

import yorevia.importer as importer
from yorevia.vault import Vault


@pytest.fixture
def library(tmp_path):
    folder = tmp_path/'photos'
    folder.mkdir()
    vault = Vault(tmp_path/'Vault')
    try:
        yield vault, folder, vault.add_source(str(folder))['id']
    finally:
        vault.close()


def scan(v,sid,force=False):
    return v.scan(sid,lambda *_:None,lambda:False,force)


def test_cancel_after_batch_resume_and_duplicates(library,monkeypatch):
    v,folder,sid=library
    for i in range(147):
        (folder/f'{i}.md').write_text(str(i))
    progress = []
    result = v.scan(sid,lambda n,total,label:progress.append((n,total)),lambda:len(progress)>=71)
    assert result['cancelled'] and result['processed']==result['added']==71
    assert progress[-1] == (71,0)
    assert v.summary()['assets']==71 and v.scan_report(sid)['status']=='cancelled'
    source, = v.summary()['sources']
    assert source['scan_processed']==71 and not source['scan_force']
    assert not {'errors','report','checkpoint'} & source.keys()
    real=importer.hash_file
    visited=[]
    def record(path,cancelled):
        visited.append(path.name)
        return real(path,cancelled)
    monkeypatch.setattr(importer,'hash_file',record)
    resumed=scan(v,sid)
    assert resumed['unchanged']==71 and resumed['added']==76 and len(visited)==76
    assert v.summary()['assets']==147 and v.scan_report(sid)['status']=='done'
    assert 'scan_processed' not in v.summary()['sources'][0]
    (folder/'copy.md').write_text('21')
    (folder/'again.txt').write_text('21')
    retry=scan(v,sid)
    assert retry['unchanged']==147 and retry['duplicates']==2 and retry['reused']==149
    assert v.summary()['assets']==147
    assert scan(v,sid,True)['unchanged']==0
    assert len(visited)==76+2+149


def test_scan_never_holds_write_lock_during_hash_and_preserves_last_checkpoint(library,monkeypatch):
    v,folder,sid=library
    for i in range(130):
        (folder/f'{i}.txt').write_text(f'Notes {i}')
    real=importer.hash_file
    def check(path,cancelled):
        with v.db() as db:
            db.execute('PRAGMA busy_timeout=50')
            db.execute('BEGIN IMMEDIATE')
        return real(path,cancelled)
    monkeypatch.setattr(importer,'hash_file',check)
    def power_loss(done,total,label):
        if done==67:
            raise SystemExit()
    with pytest.raises(SystemExit):
        v.scan(sid,power_loss,lambda:False)
    assert v.summary()['assets'] in range(64,68)
    assert v.scan_report(sid)['status']=='running'
    v.close()
    recovered=Vault(v.root)
    try:
        assert recovered.scan_report(sid)['status']=='interrupted'
        assert scan(recovered,sid)['unchanged']>=64
        assert recovered.summary()['assets']==130
    finally:
        recovered.close()


def test_scan_bounded_errors_copy_mutation_and_retry(library,monkeypatch):
    v,folder,sid=library
    image=folder/'20230101_leaf.jpg'
    Image.new('RGB',(12,12),'red').save(image)
    scan(v,sid)
    before=v.timeline()['items'][0]['id']
    for n in range(110):
        (folder/f'bad{n}.jpg').write_bytes(b'incomplete'+str(n).encode())
    Image.new('RGB',(12,12),'blue').save(image)
    orig=importer.extract
    def modify(path,*args):
        data=orig(path,*args)
        if path==image:
            path.write_bytes(path.read_bytes()+b'during-copy')
        return data
    monkeypatch.setattr(importer,'extract',modify)
    result=scan(v,sid,True)
    assert result['error_count']==111 and len(result['errors'])==100
    assert v.scan_report(sid)['error_count']==111
    assert v.summary()['assets']==1 and v.detail(before)['locations'][0]['available']==1
    monkeypatch.setattr(importer,'extract',orig)
    assert scan(v,sid)['added']==1


def test_partial_traversal_keeps_old_locations_and_skips_other_vaults(library,monkeypatch):
    v,folder,sid=library
    album=folder/'private'
    album.mkdir()
    (album/'reading.md').write_text('Archived')
    new=Vault(folder/'other')
    (new.root/'thumbs'/'hidden.md').write_text('hidden')
    new.close()
    assert scan(v,sid)['added']==1
    real=os.scandir
    def fail(path):
        if path==album:
            raise PermissionError('offline')
        return real(path)
    monkeypatch.setattr(os,'scandir',fail)
    assert scan(v,sid)['walk_error_count']==1
    assert v.timeline()['items'][0]['available']==1


def test_database_failure_rolls_back_both_sides_of_batch(library):
    v,folder,sid=library
    (folder/'hello.txt').write_text('Hi')
    with v.db() as db:
        db.execute("""CREATE TRIGGER retry_write BEFORE INSERT ON locations BEGIN
                   SELECT RAISE(ABORT, 'simulated full disk'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        scan(v,sid)
    assert v.summary()['assets']==0 and v.scan_report(sid)['status']=='interrupted'
    with v.db() as db:
        db.execute('DROP TRIGGER retry_write')
    assert scan(v,sid)['added']==1
