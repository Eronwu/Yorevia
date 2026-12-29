#!/usr/bin/env python3
"""Time association and persistence using one synthetic group and a fixed test vector."""
from contextlib import closing
from pathlib import Path
import sys
import tempfile
from time import perf_counter

import numpy as np
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'engine'))
from yorevia.vault import Vault


class SyntheticDetector:
    def __init__(self):
        self.vector=np.zeros(128,np.float32)
        self.vector[0]=1.0

    def detect(self,_path):
        return [dict(box='[0,0,1,1]', embedding=self.vector, confidence=.99,
                     crop=np.full((16,16,3),111,dtype=np.uint8))]


def run(base):
    source=base/'Synthetic'
    source.mkdir()
    engine=SyntheticDetector()
    with closing(Vault(base/'Vault')) as vault:
        for i in range(1000):
            with Image.new('RGB',(90,90),(i%128,131,120)) as photo:
                photo.save(source/f'20060701_{i:04}.jpg',comment=str(i).encode())
        sid=vault.add_source(str(source))['id']
        assert vault.scan(sid,lambda *_:None,lambda:False)['added']==1000
        with vault.db() as db:
            db.execute("INSERT INTO people VALUES('p','Sample','','')")
            db.executemany("""INSERT INTO assets(id,kind,title,captured_at,face_status,created_at)
                              VALUES(?,'photo','sample','2001-01-01','done','')""",
                           ((f'old-{i}',) for i in range(10000)))
            db.executemany("INSERT INTO faces VALUES(?,?,'p','[]',?,'',1,0,0)",
                           ((f'f{i}',f'old-{i}',engine.vector.tobytes()) for i in range(10000)))
        before=perf_counter()
        result=vault.analyze_faces(lambda *_:None,lambda:False,engine)
        elapsed=perf_counter()-before
        assert not result['errors'] and result['faces']==1000, result
        person,=vault.people()
        assert person['id']=='p' and person['count']==11000
        print(f'1,000 simulated detections assigned to one group of 10,000 in {elapsed:.2f}s. No model inference.')


if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='yorevia-face-bench-') as tmp:
        run(Path(tmp))
