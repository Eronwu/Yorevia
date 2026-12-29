"""Optional local YuNet/SFace engine. No network calls, identity lookup, or demographics."""
from __future__ import annotations
from datetime import datetime, timezone
from heapq import nlargest
from uuid import uuid4
import hashlib
import sqlite3
import json
import sys
from pathlib import Path

MODELS = {
    'face_detection_yunet_2023mar.onnx': '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4',
    'face_recognition_sface_2021dec.onnx': '0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79',
}


def model_directory() -> Path:
    if getattr(sys, 'frozen', False):
        return Path(sys._MEIPASS) / 'models'
    return Path(__file__).resolve().parents[2] / 'models'


def model_status(directory: Path | None = None) -> dict:
    directory = directory or model_directory()
    missing = [name for name in MODELS if not (directory / name).is_file()]
    return {'installed': not missing, 'missing': missing, 'engine': 'YuNet 2023 + SFace 2021 (CPU)',
            'automatic_download': False}


def normalize(vector):
    import numpy as np
    vector = np.asarray(vector, dtype=np.float32).reshape(-1)
    if not np.isfinite(vector).all() or np.linalg.norm(vector) < 1e-8:
        raise ValueError('无效的人脸特征向量')
    return vector / np.linalg.norm(vector)


def candidate(vector, prototypes: dict, excluded: set | None = None,
              threshold: float = 0.52, margin: float = 0.06) -> str | None:
    """Conservative heuristic, not a calibrated probability or biometric guarantee."""
    import numpy as np
    excluded = excluded or set()
    scored = nlargest(2, ((float(np.dot(vector, p)), key) for key, p in prototypes.items()
                     if key not in excluded and len(vector) == len(p)))
    if not scored or scored[0][0] < threshold:
        return None
    if len(scored) > 1 and scored[0][0] - scored[1][0] < margin:
        return None
    return scored[0][1]


class FaceEngine:
    def __init__(self, directory: Path | None = None):
        import cv2
        self.directory = directory or model_directory()
        for name, digest in MODELS.items():
            file = self.directory / name
            if not file.is_file():
                raise ValueError('尚未安装本地人像模型。开发版先运行 python scripts/fetch_models.py；应用不会自动联网。')
            if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
                raise ValueError('本地模型校验失败，请重新安装官方模型。')
        self.detector = cv2.FaceDetectorYN.create(str(self.directory / list(MODELS)[0]), '', (320, 320), 0.90, 0.30, 5000)
        self.recognizer = cv2.FaceRecognizerSF.create(str(self.directory / list(MODELS)[1]), '')
        cv2.setNumThreads(2)

    def detect(self, path: Path) -> list[dict]:
        import cv2
        import numpy as np
        from .media import load_photo
        image = load_photo(path)
        image.thumbnail((1600, 1600))
        bgr = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)
        height, width = bgr.shape[:2]
        self.detector.setInputSize((width, height))
        _, detections = self.detector.detect(bgr)
        result = []
        if detections is None:
            return result
        for face in detections:
            if min(float(face[2]), float(face[3])) < 24:
                continue
            aligned = self.recognizer.alignCrop(bgr, face)
            vector = normalize(self.recognizer.feature(aligned))
            result.append({'box': json.dumps([float(face[0]/width), float(face[1]/height),
                                               float(face[2]/width), float(face[3]/height)]),
                           'embedding': vector, 'confidence': float(face[-1]),
                           'crop': cv2.cvtColor(aligned, cv2.COLOR_BGR2RGB)})
        return result


def _membership(db, cancelled):
    """Read each active vector once, including corrections made since the last job."""
    import numpy as np
    totals={}
    for index,(person,raw) in enumerate(db.execute('SELECT person_id,embedding FROM faces WHERE ignored=0')):
        if index%256==0 and cancelled():
            raise InterruptedError
        vector=np.frombuffer(raw,dtype='<f4')
        if person in totals:
            totals[person]+=vector
        else:
            totals[person]=vector.copy()
    # Unit-normalizing a sum gives the same direction as normalizing its mean.
    return totals,{person:normalize(total) for person,total in totals.items()}


def _assign(db, directory, asset, detections, totals, centers, cancelled):
    """Commit the photo before changing the in-memory matching state."""
    import numpy as np
    from PIL import Image
    from .media import write_jpeg
    sums,updates={},{}
    used=set()
    outputs=[]
    committed=False
    try:
        with db:
            for detection in detections:
                if cancelled():
                    raise InterruptedError
                vector=np.asarray(detection['embedding'],dtype='<f4').reshape(-1)
                person=candidate(vector,centers,used)
                if person is None:
                    person=uuid4().hex
                    created=datetime.now(timezone.utc).isoformat(timespec='seconds')
                    db.execute("INSERT INTO people VALUES(?,'','',?)",(person,created))
                # Only one crop per group in a frame. Other detections cannot
                # use a still-uncommitted change to this person's center.
                used.add(person)
                sums[person]=totals[person]+vector if person in totals else vector.copy()
                updates[person]=normalize(sums[person])
                face=uuid4().hex
                path=directory/f'{face}.jpg'
                outputs.append(path)
                write_jpeg(Image.fromarray(detection['crop']),path,(160,160))
                db.execute('INSERT INTO faces VALUES(?,?,?,?,?,?,?,0,0)',
                           (face,asset,person,detection['box'],vector.tobytes(),path.name,detection['confidence']))
            if cancelled():
                raise InterruptedError
            db.execute("UPDATE assets SET face_status='done' WHERE id=?",(asset,))
        committed=True
    finally:
        if not committed:
            for path in outputs:
                path.unlink(missing_ok=True)
                path.with_suffix('.tmp').unlink(missing_ok=True)
    totals.update(sums)
    centers.update(updates)
    return len(updates)


def analyze(vault, progress, cancelled, engine=None):
    from .media import file_signature, hash_file
    engine=engine or FaceEngine()
    result=dict(faces=0,processed=0,errors=[],error_count=0,cancelled=False)
    with vault.db() as db:
        # Snapshot the IDs in a connection-local table. Page through that list
        # without keeping a main-database read transaction open during inference.
        db.execute("""CREATE TEMP TABLE pending_photos AS SELECT a.id FROM assets a
                      WHERE a.kind='photo' AND a.face_status<>'done'
                      AND EXISTS(SELECT 1 FROM locations l WHERE l.asset_id=a.id AND l.available=1)
                      ORDER BY a.captured_at,a.id""")
        total=db.execute('SELECT count(*) FROM pending_photos').fetchone()[0]
        if not total:
            return result
        progress(0,total,'正在读取已有人像分组')
        try:
            totals,centers=_membership(db,cancelled)
            while result['processed']<total:
                rows=db.execute('SELECT id FROM pending_photos WHERE rowid>? ORDER BY rowid LIMIT 128',
                                (result['processed'],)).fetchall()
                for asset, in rows:
                    if cancelled():
                        raise InterruptedError
                    try:
                        path=vault._asset_path(db,asset)
                        before=file_signature(path.stat(follow_symlinks=False))
                        if hash_file(path,cancelled)!=asset:
                            raise ValueError('原件内容已变化，请重新扫描后再分析人像。')
                        detections=engine.detect(path)
                        if file_signature(path.stat(follow_symlinks=False))!=before:
                            raise ValueError('原件内容已变化，请重新扫描后再分析人像。')
                        result['faces']+=_assign(db,vault.root/'faces',asset,detections,totals,centers,cancelled)
                    except (InterruptedError,MemoryError,sqlite3.Error):
                        raise
                    except Exception as exc:
                        result['error_count']+=1
                        if len(result['errors'])<100:
                            result['errors'].append({'asset_id':asset,'message':str(exc)[:300]})
                        with db:
                            db.execute("UPDATE assets SET face_status='error' WHERE id=?",(asset,))
                    result['processed']+=1
                    progress(result['processed'],total,'本地人像归类')
        except InterruptedError:
            result['cancelled']=True
    return result
