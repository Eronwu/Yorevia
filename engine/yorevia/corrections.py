"""Transactional edits to face group membership, independent of recognition.

Only IDs, grouping flags, profile/relationship text and affected references
are journalled. Never duplicate embeddings, crops or narrative content.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from uuid import uuid4

HISTORY_LIMIT = 20
STALE = '人像分组已变化，请重新打开人物核对。'
CONFLICT = '相关人物或引用已更改，无法安全撤销。原有记录已保留。'


def _rows(db, sql, values):
    return [list(r) for r in db.execute(sql,values)]


def _group(db, owners):
    slots=','.join('?' for _ in owners)
    return {
        'people':_rows(db,f'SELECT id,name,description,created_at FROM people WHERE id IN ({slots}) ORDER BY id',owners),
        'faces':_rows(db,f'''SELECT id,person_id,locked,ignored FROM faces
                           WHERE person_id IN ({slots}) ORDER BY id''',owners),
        'relations':_rows(db,f'''SELECT id,a,b,label,start_date,end_date FROM relationships
                  WHERE a IN ({slots}) OR b IN ({slots}) ORDER BY id''',owners*2),
        'stories':_rows(db,f'''SELECT r.story_id,r.person_id,s.updated_at FROM story_people r
                  JOIN stories s ON s.id=r.story_id WHERE r.person_id IN ({slots})
                  ORDER BY r.story_id,r.person_id''',owners),
        'drafts':_rows(db,f'''SELECT r.draft_id,r.person_id,d.updated_at FROM draft_people r
                  JOIN story_drafts d ON d.draft_id=r.draft_id WHERE r.person_id IN ({slots})
                  ORDER BY r.draft_id,r.person_id''',owners)
    }


def _current(db, scope):
    if 'group' in scope:
        return _group(db,scope['group'])
    ids=scope['faces']
    slots=','.join('?' for _ in ids)
    result={'faces':_rows(db,f'''SELECT id,person_id,locked,ignored FROM faces
                               WHERE id IN ({slots}) ORDER BY id''',ids)}
    if scope.get('created'):
        # Undo may only remove an untouched profile that this split created.
        result['created']=_group(db,[scope['created']])
    if not db.execute('SELECT 1 FROM people WHERE id=?',(scope['source'],)).fetchone():
        raise ValueError(CONFLICT)
    return result


def _digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def remember(db, action, scope, before, owner, other, count):
    stamp=datetime.now(timezone.utc).isoformat(timespec='microseconds')
    record=uuid4().hex
    expected=_digest(_current(db,scope))
    db.execute('''INSERT INTO correction_history
        (id,action,owner_id,owner_name,other_name,quantity,created_at,payload,expected)
        VALUES(?,?,?,?,?,?,?,?,?)''',(record,action,owner[0],owner[1],other,count,stamp,
                json.dumps([scope,before],ensure_ascii=False,separators=(',',':')),expected))
    db.execute('DELETE FROM correction_history WHERE seq NOT IN (SELECT seq FROM correction_history ORDER BY seq DESC LIMIT ?)',
               (HISTORY_LIMIT,))
    return record


def history(db):
    return [dict(row) for row in db.execute('''SELECT id,action,owner_id,owner_name,other_name,quantity,created_at
        FROM correction_history ORDER BY seq DESC LIMIT ?''',(HISTORY_LIMIT,))]


def preview(db, keep, merge):
    if keep==merge:
        raise ValueError('不能合并同一个人物')
    before=_group(db,[keep,merge])
    if len(before['people'])!=2:
        raise ValueError('人物不存在')
    shared=db.execute('''SELECT count(DISTINCT f.asset_id) FROM faces f
            JOIN faces g ON g.asset_id=f.asset_id AND g.person_id=? AND g.ignored=0
            WHERE f.person_id=? AND f.ignored=0''',(keep,merge)).fetchone()[0]
    return before,dict(
        # Bind the direction too. Swapping the two groups changes the result.
        version=_digest([keep,merge,before]),shared=shared,
        faces=sum(row[1]==merge for row in before['faces']),
        relationships=sum(merge in row[1:3] for row in before['relations']),
        mutual=sum(keep in row[1:3] and merge in row[1:3] for row in before['relations']),
        stories=sum(row[1]==merge for row in before['stories']),
        drafts=sum(row[1]==merge for row in before['drafts']))


def correct(db, action: str, person_id: str, face_ids: list, target_id=None, name='', expected=None):
    if (action not in ('confirm','move','split','ignore','restore') or not isinstance(face_ids,list)
            or not 1<=len(face_ids)<=100 or not all(isinstance(i,str) and i for i in face_ids)
            or len(set(face_ids))!=len(face_ids)):
        raise ValueError('请选择 1 至 100 张人像。')
    if not isinstance(name,str) or len(name)>100:
        raise ValueError('名字过长')
    db.execute('BEGIN IMMEDIATE')
    owner=db.execute('SELECT id,name FROM people WHERE id=?',(person_id,)).fetchone()
    if not owner:
        raise ValueError(STALE)
    scope={'faces':face_ids,'source':person_id}
    destination=person_id
    other=''
    if action=='move':
        match=db.execute('SELECT name FROM people WHERE id=?',(target_id,)).fetchone()
        if not match or target_id==person_id:
            raise ValueError('请选择另一位人物。')
        destination,other=target_id,match[0]
    elif action=='split':
        destination=scope['created']=uuid4().hex
        other=name.strip()
    before=_current(db,scope)
    rows=before['faces']
    if len(rows)!=len(face_ids) or any(p!=person_id or hidden!=int(action=='restore') for _,p,locked,hidden in rows):
        raise ValueError(STALE)
    if expected is not None and expected!={i:locked for i,_,locked,_ in rows}:
        raise ValueError(STALE)
    if action=='confirm' and all(row[2] for row in rows):
        raise ValueError('所选人像已全部确认。')
    if action=='split':
        db.execute('INSERT INTO people VALUES(?,?,?,?)',(destination,other,'',
                   datetime.now(timezone.utc).isoformat(timespec='seconds')))
    db.executemany('UPDATE faces SET person_id=?,locked=1,ignored=? WHERE id=?',
                   [(destination,int(action=='ignore'),face) for face in face_ids])
    record=remember(db,action,scope,before,owner,other,len(rows))
    return {'person_id':destination,'correction_id':record,'count':len(rows)}


def _restore_faces(db,rows):
    db.executemany('UPDATE faces SET person_id=?,locked=?,ignored=? WHERE id=?',
                   [(p,locked,hidden,i) for i,p,locked,hidden in rows])


def bump_references(db, donor):
    """Invalidate open editors before changing the links to this person.

    Rebase only drafts already based on the current saved story. A draft
    whose story has independently changed must still report that conflict.
    """
    stamp=datetime.now(timezone.utc).isoformat(timespec='microseconds')
    db.execute('''WITH affected AS (
                  SELECT s.id,s.updated_at FROM stories s JOIN story_people sp ON sp.story_id=s.id
                  WHERE sp.person_id=?
              ) UPDATE story_drafts SET revision=revision+1,
                  base_updated_at=CASE WHEN (story_id,base_updated_at) IN (SELECT * FROM affected)
                                       THEN ? ELSE base_updated_at END
              WHERE draft_id IN (SELECT draft_id FROM draft_people WHERE person_id=?)
                 OR (story_id,base_updated_at) IN (SELECT * FROM affected)''',(donor,stamp,donor))
    db.execute('''UPDATE stories SET updated_at=? WHERE id IN
                  (SELECT story_id FROM story_people WHERE person_id=?)''',(stamp,donor))


def _restore_merge(db, group, before):
    keep,donor=group
    for person,name,description,created in before['people']:
        if person==keep:
            db.execute('UPDATE people SET name=?,description=? WHERE id=?',(name,description,person))
        elif person==donor:
            db.execute('INSERT INTO people VALUES(?,?,?,?)',(person,name,description,created))
    _restore_faces(db,before['faces'])
    db.execute('DELETE FROM relationships WHERE a=? OR b=?',(keep,keep))
    db.executemany('INSERT INTO relationships VALUES(?,?,?,?,?,?)',before['relations'])
    db.execute('DELETE FROM story_people WHERE person_id=?',(keep,))
    db.executemany('INSERT INTO story_people VALUES(?,?)',[row[:2] for row in before['stories']])
    db.execute('DELETE FROM draft_people WHERE person_id=?',(keep,))
    db.executemany('INSERT INTO draft_people VALUES(?,?)',[row[:2] for row in before['drafts']])
    bump_references(db, donor)


def undo(db, correction_id):
    db.execute('BEGIN IMMEDIATE')
    row=db.execute('SELECT * FROM correction_history WHERE id=?',(correction_id,)).fetchone()
    if not row:
        raise ValueError('这次纠错已撤销或记录已过期。')
    scope,before=json.loads(row['payload'])
    if _digest(_current(db,scope))!=row['expected']:
        raise ValueError(CONFLICT)
    if row['action']=='merge':
        _restore_merge(db,scope['group'],before)
    else:
        _restore_faces(db,before['faces'])
        if row['action']=='split':
            db.execute('DELETE FROM people WHERE id=?',(scope['created'],))
    db.execute('DELETE FROM correction_history WHERE id=?',(correction_id,))
    return {'person_id':row['owner_id'],'count':row['quantity']}
