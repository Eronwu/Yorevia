#!/usr/bin/env python3
"""Time a real import and unchanged rescan on disposable, synthetic JPEG files."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from time import perf_counter
import json
import sys
import tempfile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
from yorevia.vault import Vault
from yorevia import backup
from yorevia.media import hash_file


def run(count: int, width: int, height: int, flat: bool, round_trip: bool):
    with tempfile.TemporaryDirectory(prefix='yorevia-jpeg-bench-') as folder:
        root = Path(folder)
        source = root / 'Synthetic'
        for i in range(count):
            album = source if flat else source / f'Album-{i//500:04d}'
            if i == 0 or i % 500 == 0:
                album.mkdir(exist_ok=True,parents=True)
            # A different comment keeps even near-identical flat JPEGs distinct.
            with Image.new('RGB', (width, height), (i % 251, i // 251 % 251, i % 113)) as image:
                image.save(album/f'{1999+i%25}0603_test-{i:07d}.jpg', comment=str(i).encode())
        print(f'{count:,} synthetic JPEGs, {width}×{height}, flat={flat}', flush=True)
        with closing(Vault(root/'Vault')) as vault:
            sid = vault.add_source(str(source))['id']
            for phase in ('first', 'unchanged'):
                start = perf_counter()
                def progress(done, total, label):
                    if done and done < count and done % 10000 == 0:
                        print(f'{phase} {done:,} in {perf_counter()-start:.2f}s', flush=True)
                result = vault.scan(sid, progress, lambda: False)
                elapsed = perf_counter()-start
                assert result['processed'] == count and not result['errors'] and not result['cancelled'], result
                assert result['added' if phase=='first' else 'reused'] == count, result
                stats = dict(phase=phase, seconds=round(elapsed,2), files_per_second=round(count/elapsed,1))
                if sys.platform.startswith('linux'):
                    import resource
                    stats['process_peak_MiB'] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,1)
                print(json.dumps(stats),flush=True)
            assert vault.summary()['assets']==count
            assert sum(1 for _ in (vault.root/'thumbs').glob('*.jpg'))==count
            with vault.db() as db:
                assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
                assert not db.execute('PRAGMA foreign_key_check').fetchall()
            if round_trip:
                def noop(*args):
                    return False
                started=perf_counter()
                record=backup.create(vault,root,True,noop,noop)
                assert record['files']==count*2+2
                copied=perf_counter()
                verified=backup.verify(record['path'],noop,noop)
                checked=perf_counter()
                restored=backup.restore(record['path'],verified['manifest_id'],root,vault,noop,noop)
                finished=perf_counter()
                with closing(Vault(Path(restored['path']))) as copy:
                    assert copy.summary()['assets']==count
                    sample=copy.timeline()['items'][0]['id']
                    assert copy.asset_path(sample).is_relative_to(copy.root.parent/'Originals')
                    assert copy.image(asset_id=sample)['data']
                    # Re-read the published destination independently of the
                    # backup reader. Keep this assurance pass out of restore time.
                    checked_items=0
                    with copy.db() as db:
                        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
                        assert not db.execute('PRAGMA foreign_key_check').fetchall()
                        for folder,rel,key,thumb in db.execute('''SELECT s.root,l.relative_path,a.id,a.thumb
                              FROM locations l JOIN assets a ON a.id=l.asset_id
                              JOIN sources s ON s.id=l.source_id WHERE l.available=1'''):
                            original=Path(folder)/rel
                            assert original.is_relative_to(copy.root.parent/'Originals')
                            assert hash_file(original)==key
                            assert (copy.root/'thumbs'/thumb).read_bytes()==(vault.root/'thumbs'/thumb).read_bytes()
                            checked_items+=1
                    assert checked_items==count
                print(json.dumps(dict(files=record['files'],bytes=record['bytes'],
                      backup_and_check_s=round(copied-started,2),verify_s=round(checked-copied,2),
                      restore_s=round(finished-checked,2),reread_pairs=checked_items,
                      reread_s=round(perf_counter()-finished,2))),flush=True)


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--count',type=int,default=1000)
    parser.add_argument('--width',type=int,default=160)
    parser.add_argument('--height',type=int,default=90)
    parser.add_argument('--flat',action='store_true')
    parser.add_argument('--round-trip',action='store_true',help='Also back up originals, verify and restore a copy')
    args=parser.parse_args()
    if min(args.count, args.width, args.height)<1 or args.width*args.height>80_000_000:
        parser.error('Use positive dimensions and count with at most 80 million pixels.')
    run(args.count,args.width,args.height,args.flat,args.round_trip)
