"""OLU3 local pilot. Start with python runner.py live --watch."""
import argparse, datetime as dt, json, os, sqlite3, sys, time
from pathlib import Path
import sources, modules, view

BASE=Path(__file__).resolve().parent
def now():return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
def encode(o):return json.dumps(o,ensure_ascii=False,indent=2)
def atom(file,text):
    tmp=file.with_suffix(file.suffix+'.tmp')
    tmp.write_text(text,encoding='utf-8')
    os.replace(tmp,file)

def cycle(root,mode,loader=None):
    root=Path(root)/mode
    root.mkdir(exist_ok=True,parents=True)
    db=sqlite3.connect(root/'state.sqlite',timeout=1,isolation_level=None)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS checkpoints(k TEXT PRIMARY KEY, rev TEXT);
      CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, t TEXT, k TEXT, kind TEXT, value TEXT);
      CREATE TABLE IF NOT EXISTS releases(id INTEGER PRIMARY KEY,t TEXT,rev TEXT,observation TEXT);
    """)
    try:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT rev,observation FROM releases ORDER BY id DESC LIMIT 1').fetchone()
        prior=json.loads(previous[1]) if previous else {}
        if loader:data=loader()
        elif mode=='demo':data=json.loads((BASE/'fixtures/reference.json').read_text(encoding='utf-8'))
        else:data=sources.capture(root/'evidence',prior=prior.get('reports'),select=lambda x:modules.warning(x)['tags'])
        out=modules.analyze(data); stamp=now()
        # Hash semantic observations only. Changing markup should not raise an alert.
        rev=modules.digest([sources.POLICY,out,data['ballot'],data['window']])
        fresh=mode=='live' and 0<=(dt.datetime.now(dt.timezone.utc).date()-dt.date.fromisoformat(data['window'][1])).days<=2
        changes=0
        for item in out['M3']+[{'key':'finance','tags':['finance'],'payload':{k:out[k] for k in ('M1','M2','M4')}},
                                {'key':'ballot','tags':['rollcall'],'digest':modules.digest(data['ballot'])}]:
            key=item['key']; value=modules.digest(item)
            old=db.execute("SELECT rev FROM checkpoints WHERE k=?",(key,)).fetchone()
            if old and old[0]==value:continue
            kind='BASELINE' if not previous else ('REVISED' if old else 'NEW')
            if item['tags'] or old:
                db.execute("INSERT INTO history(t,k,kind,value) VALUES(?,?,?,?)",(stamp,key,kind,encode(item)))
                if previous:changes+=1
            db.execute("INSERT OR REPLACE INTO checkpoints VALUES(?,?)",(key,value))
        if not previous or previous[0]!=rev or data['evidence']!=prior.get('evidence'):
            db.execute("INSERT INTO releases(t,rev,observation) VALUES(?,?,?)",(stamp,rev,encode(data)))
        history=[dict(id=i,t=t,key=k,kind=v,event=json.loads(o)) for i,t,k,v,o in
                 db.execute("SELECT * FROM history ORDER BY id DESC LIMIT 100")]
        report=dict(version=sources.POLICY,mode=mode,checked=stamp,window=data['window'],release=rev,
                    vote_source=data.get('vote_source','archive_2026-12-31'),source_window_current=fresh,evidence=data['evidence'],ballot=data['ballot'],history=history,**out)
        status=dict(state='OK' if fresh else ('SNAPSHOT' if mode=='demo' else 'STALE_WINDOW'),
                    vote_source=report['vote_source'],changes=changes,release=rev,checked=stamp,mode=mode)
        page=view.render(report,status)
        # One self-contained HTML file is the canonical local view.
        db.commit()
        atom(root/'report.json',encode(report))
        atom(root/'index.html',page)
        atom(root/'status.json',encode(status))
        return status
    except Exception as e:
        if not db.in_transaction: raise
        db.rollback()
        failure=dict(state='DEGRADED',checked=now(),reason=type(e).__name__,mode=mode)
        atom(root/'status.json',encode(failure))
        if (root/'report.json').exists():
            last=json.loads((root/'report.json').read_text(encoding='utf-8'))
            atom(root/'index.html',view.render(last,failure))
        else:atom(root/'index.html','<!doctype html><meta charset="utf-8"><h1>OLU 3 • Дані недоступні</h1><p>Помилка завантаження. Перевірте status.json.</p>')
        raise
    finally:db.close()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['demo','live'])
    parser.add_argument('--root',default=BASE/'out',type=Path)
    parser.add_argument('--watch',action='store_true')
    parser.add_argument('--interval',type=int,default=3600)
    args=parser.parse_args()
    if args.interval<(900 if args.mode=='live' else 1):parser.error('Minimum live interval 900 s, demo 1 s')
    while True:
        try:
            print(encode(cycle(args.root,args.mode)),flush=True)
        except Exception as e:
            print(f'OLU cycle failed: {type(e).__name__}: {e}',file=sys.stderr,flush=True)
            if not args.watch:return 1
        if not args.watch:return 0
        time.sleep(args.interval)
if __name__=='__main__':sys.exit(main())

