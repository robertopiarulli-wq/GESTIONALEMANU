"""Transactional Hrana HTTP adapter for the existing SQLite CRUD."""
import json
import re
import urllib.request
from dataclasses import dataclass, field
from contextlib import contextmanager
from urllib.parse import urlsplit

@dataclass(frozen=True)
class TursoDatabase:
    url: str
    token: str = field(repr=False)

    def __post_init__(self):
        u = urlsplit(self.url)
        if u.scheme not in ('libsql', 'https') or not u.hostname or not u.hostname.endswith('.turso.io') or u.username or u.password or u.port or u.path not in ('', '/') or u.query or u.fragment:
            raise ValueError('URL Turso non valido')
        if not re.fullmatch(r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', self.token):
            raise ValueError('Token Turso non valido')

def table_sql(sql):
    return re.sub(r'\b(attivita|log_operazioni|idx_stato|idx_fonte)\b', lambda m: m[0]+'_manu', sql)

def encode(v):
    if v is None: return {'type':'null'}
    if isinstance(v, int): return {'type':'integer','value':str(int(v))}
    if isinstance(v, float): return {'type':'float','value':v}
    if isinstance(v, str): return {'type':'text','value':v}
    raise TypeError('Tipo SQL non supportato')

def decode(v):
    t=v['type']
    if t=='null': return None
    if t=='integer': return int(v['value'])
    if t=='float': return float(v['value'])
    if t=='text': return v['value']
    raise ValueError('Tipo risposta SQL non supportato')

class Cursor:
    def __init__(self, result):
        names=[c['name'] for c in result['cols']]
        self.description=[(n,None,None,None,None,None,None) for n in names]
        self.rows=[dict(zip(names,map(decode,row))) for row in result['rows']]
        self.rowcount=result['affected_row_count']
    def fetchone(self): return self.rows.pop(0) if self.rows else None
    def fetchall(self):
        rows,self.rows=self.rows,[]
        return rows

class Connection:
    def __init__(self, db):
        self.db=db
        self.endpoint=db.url.replace('libsql://','https://',1).rstrip('/')+'/v2/pipeline'
        self.baton=None
    def request(self, requests):
        req=urllib.request.Request(self.endpoint, data=json.dumps({'baton':self.baton,'requests':requests},allow_nan=False).encode(),headers={'Authorization':'Bearer '+self.db.token,'Content-Type':'application/json'},method='POST')
        with urllib.request.urlopen(req,timeout=30) as response:
            data=json.load(response)
        self.baton=data.get('baton')
        results=data['results']
        if len(results)!=len(requests): raise RuntimeError('Risposta Turso incompleta')
        if any(r['type']!='ok' for r in results): raise RuntimeError('Operazione SQL Turso fallita')
        return results
    def execute(self, sql, params=()):
        return self.execute_many([(sql,params)])[0]
    def execute_many(self, statements):
        requests=[{'type':'execute','stmt':{'sql':table_sql(sql),'args':[encode(v) for v in params],'named_args':[],'want_rows':True}} for sql,params in statements]
        return [Cursor(r['response']['result']) for r in self.request(requests)]
    def executescript(self, sql):
        self.execute_many([(s,()) for s in sql.split(';') if s.strip()])
    def close(self):
        if self.baton: self.request([{'type':'close'}])

@contextmanager
def turso_connection(db):
    conn=Connection(db)
    try:
        conn.execute('BEGIN')
        if not conn.baton: raise RuntimeError('Sessione Turso non disponibile')
        yield conn
        conn.execute('COMMIT')
    except BaseException:
        if conn.baton:
            try: conn.execute('ROLLBACK')
            except Exception: pass
        raise
    finally:
        try: conn.close()
        except Exception: pass
