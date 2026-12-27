"""正式任期不随参观建筑改变。临时岗位只在本人显式开启的实训上下文内有效。"""
from uuid import uuid4

from fastapi import HTTPException

from .round import now

TRACKS = {
    'cafe': ('门店经营经理', ('trial', 'S2-A', 'S2-B', 'S2-C', 'S2-D')),
    'bank': ('银行信贷经理', ('E-03', 'S3-A', 'S3-D', 'S3-B')),
    'supply': ('采购与供应链经理', ('E-02', 'S4-A', 'S4-B')),
    'competition': ('商圈经济研究员', ('E-04', 'D-02', 'S5-A', 'S5-B')),
    'digital': ('商业分析师', ('D-01', 'D-03', 'D-04')),
}
TRACK_BY_CODE = {code: k for k, (_, codes) in TRACKS.items() for code in codes}
HEADER = 'X-Town-Practice'


def placement(db, owner, track, previous):
    if track is None:
        # 旧窗口的退出请求即便晚到，也不能撤销新窗口刚确认的岗位。
        db.execute('UPDATE placements SET ticket=NULL WHERE owner=? AND ticket=?', (owner, previous))
        return {'ticket': None}
    db.execute('UPDATE placements SET ticket=NULL WHERE owner=? AND ticket IS NOT NULL', (owner,))
    ticket, stamp = uuid4().hex, now()
    db.execute('INSERT INTO placements(owner,track,started,last_visit,ticket) VALUES(?,?,?,?,?) '
               'ON CONFLICT(owner,track) DO UPDATE SET last_visit=excluded.last_visit,ticket=excluded.ticket',
               (owner, track, stamp, stamp, ticket))
    return dict(track=track, role=TRACKS[track][0], ticket=ticket)


def require(db, owner, request, code):
    ticket = request.headers.get(HEADER)
    if code == 'solo':
        if ticket:
            raise HTTPException(403, '请退出岗位实训，再办理正式经营业务。')
        return
    if not ticket or not db.execute('SELECT 1 FROM placements WHERE owner=? AND track=? AND ticket=?',
                                    (owner, TRACK_BY_CODE[code], ticket)).fetchone():
        raise HTTPException(403, '请回到岗位页确认实训身份。若在别处换岗，请重新进入本档案。')


def profiles(db, owner):
    rows = db.execute('SELECT track, started, last_visit FROM placements WHERE owner=? ORDER BY last_visit DESC', (owner,))
    return {r['track']: dict(role=TRACKS[r['track']][0], started=r['started'], last_visit=r['last_visit']) for r in rows}
