"""Synthetic production workloads. Linux PASS requires real 512 MiB / 0.5 CPU cgroups.

--functional-only permits local workload validation; it can NEVER emit resource PASS.
Only the allowlisted numeric report is exportable; never archive /var/data or logs.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime,timedelta,timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import socket
import sqlite3
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
import urllib.request
import urllib.error
import uuid

ROOT=Path(__file__).resolve().parents[2]
OUTPUT=ROOT/'build/render_starter_linux/result.json'
STATE={'stress_level':7,'cognitive_fatigue':6,'social_need':0}
PROFILE={'green_pref':.55,'water_pref':.60,'open_pref':.65,'max_accept_min':60.,'transport_mode':'walk'}
HEADERS={'Origin':'https://verification.invalid'}
TEXT='synthetic capacity fixture'


def numbers(path):
    return {line.split()[0]:int(line.split()[1]) for line in path.read_text().splitlines()}


def cgroup(root=Path('/sys/fs/cgroup')):
    # Deliberately require observable cgroup v2, rather than guess v1/host limits.
    quota,period=(root/'cpu.max').read_text().split()
    limit=(root/'memory.max').read_text().strip()
    cpu=numbers(root/'cpu.stat');events=numbers(root/'memory.events')
    return {'memory_limit':None if limit=='max' else int(limit),
        'cpu_quota':None if quota=='max' else int(quota)/int(period),
        'memory_peak':int((root/'memory.peak').read_text()),
        'usage_usec':cpu['usage_usec'],'oom':events.get('oom',0),'oom_kill':events.get('oom_kill',0)}


def valid_limits(snapshot):
    return snapshot['memory_limit']==512*1024**2 and snapshot['cpu_quota']==.5


def rss(pid):
    values={line.split(':')[0]:line.split(':')[1].strip() for line in Path(f'/proc/{pid}/status').read_text().splitlines() if ':' in line}
    return int(values['VmHWM'].split()[0])*1024


def request(port,path,body=None,headers=None):
    started=time.monotonic()
    req=urllib.request.Request(f'http://127.0.0.1:{port}'+path,
        data=None if body is None else json.dumps(body).encode(),
        headers={'Content-Type':'application/json',**(headers or {})})
    try:
        with urllib.request.urlopen(req,timeout=10) as response:
            raw=response.read();value=json.loads(raw) if response.headers.get('Content-Type','').startswith('application/json') else None
            return response.status,value,dict(response.headers),time.monotonic()-started
    except urllib.error.HTTPError as error:
        # Never include a request body, cookie or provider response in reports/errors.
        try:
            value=json.loads(error.read())
            detail=value.get('detail') if isinstance(value,dict) else None
        except (ValueError,TypeError):detail=None
        safe={'detail':'authentication_busy'} if detail=='authentication_busy' else None
        return error.code,safe,dict(error.headers),time.monotonic()-started


def summary(rows):
    times=sorted(r[3] for r in rows)
    return {'statuses':dict(Counter(str(r[0]) for r in rows)),
        'expected_overloads':sum(r[0]==503 and r[1]=={'detail':'authentication_busy'} for r in rows),
        'unexpected_errors':sum(r[0]>=400 and not (r[0]==503 and r[1]=={'detail':'authentication_busy'}) for r in rows),
        'latency_max_seconds':round(max(times),3),
        'latency_p50_seconds':round(times[len(times)//2],3)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--functional-only',action='store_true')
    args=parser.parse_args()
    OUTPUT.parent.mkdir(parents=True,exist_ok=True)
    report={'result':'NOT_RUN','linux_resource_verified':False,'provider_network_calls':0,'phases':{},
        'source_revision':os.getenv('HEALINGPATH_VERIFICATION_REVISION','local-unpublished')}
    process=None;server_pid=None;log=None
    private=Path(tempfile.mkdtemp(prefix='HealingPath-Linux-verification-')) if args.functional_only else Path('/var/data/verification')
    path=private/'synthetic.db'
    env={k:v for k,v in os.environ.items() if not k.startswith(('HEALINGPATH_','OPENAI','GOOGLE_MAPS','UVICORN_')) and k not in ('RENDER','WEB_CONCURRENCY')}
    env.update(HEALINGPATH_DATABASE_URL='sqlite:///'+str(path),HEALINGPATH_COOKIE_SECURE='true',
        HEALINGPATH_TRUSTED_ORIGINS='https://verification.invalid',HEALINGPATH_PROXY_MODE='direct',
        HEALINGPATH_ENVIRONMENT='production',HEALINGPATH_PASSWORD_CONCURRENCY='2',
        HEALINGPATH_TEXT_ANALYSIS_ENABLED='false',HEALINGPATH_ROUTES_ENABLED='false',
        PYTHONDONTWRITEBYTECODE='1',
        HEALINGPATH_CAPACITY_TEST='synthetic-only',PYTHONPATH=sysconfig.get_path('purelib')+os.pathsep+str(ROOT))
    samples=[];stop=threading.Event();watcher=None;baseline=None;started=time.monotonic()
    def operation(*args):
        subprocess.run([sys.executable,'-B','-m','scripts.deployment',*args],cwd=ROOT,env=env,
            check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30)
    def spawn(port,normal=False):
        nonlocal process,server_pid,log
        if log:log.close()
        log=open(private/'server.log','wb')
        env['PORT']=str(port)
        command=([sys._base_executable,'-B','-m','scripts.deployment','start'] if normal else
            [sys._base_executable,'-B','-m','uvicorn','--app-dir','verification/render_starter','probe:app',
             '--host','127.0.0.1','--port',str(port),'--workers','1','--limit-concurrency','32','--no-proxy-headers','--no-access-log'])
        process=subprocess.Popen(command,cwd=ROOT,env=env,stdout=log,stderr=log)
        server_pid=process.pid
        deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            code=process.poll()
            # Windows CRT exec may hand off to a replacement PID and exit 0.
            # Linux exec retains the measured PID; do not hide a failed worker.
            if code is not None and not (normal and os.name=='nt' and code==0):raise RuntimeError('startup')
            try:
                if request(port,'/api/ready')[0]==200:
                    if normal and os.name=='nt':
                        found=re.search(rb'Started server process \[(\d+)\]',(private/'server.log').read_bytes())
                        if not found:raise RuntimeError('replacement worker identification')
                        server_pid=int(found[1])
                    return
            except OSError:pass
            time.sleep(.1)
        raise TimeoutError('startup')
    def terminate():
        nonlocal process,server_pid
        if process:
            if os.name=='nt' and server_pid and server_pid!=process.pid:
                # Only this run's replacement PID, read from its private server log.
                subprocess.run(['taskkill','/PID',str(server_pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait()
            process=None
            server_pid=None
    def bootstrap(port):
        status,value,h,_=request(port,'/api/auth/csrf');assert status==200
        return {**HEADERS,'Cookie':h['set-cookie'].split(';')[0],'X-CSRF-Token':value['csrf_token']}
    def invite():
        token=secrets.token_urlsafe(32);now=datetime.now(timezone.utc).replace(tzinfo=None)
        with closing(sqlite3.connect(path)) as db:
            db.execute('INSERT INTO registration_invites(id,token_digest,created_at,expires_at) VALUES(?,?,?,?)',
                (str(uuid.uuid4()),hashlib.sha256(token.encode()).digest(),now.isoformat(' '),(now+timedelta(hours=1)).isoformat(' ')));db.commit()
        return token
    def burst(callback,count=15):
        barrier=threading.Barrier(count)
        def call(i):barrier.wait();return callback(i)
        with ThreadPoolExecutor(count) as pool:return list(pool.map(call,range(count)))
    try:
        if not args.functional_only:
            if sys.platform!='linux':raise RuntimeError('Linux cgroup runner required')
            baseline=cgroup();assert valid_limits(baseline)
        assert not path.exists()  # Never use an existing database, even if named synthetic.
        operation('init-db');operation('check')
        with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        def monitor():
            while not stop.wait(.02):
                if sys.platform=='linux' and process:
                    try:samples.append(rss(process.pid))
                    except (OSError,KeyError):pass
        watcher=threading.Thread(target=monitor,daemon=True);watcher.start()
        startup_started=time.monotonic();spawn(port)
        assert request(port,'/api/health')[0]==200
        report['startup']={'ready':200,'health':200,'seconds':round(time.monotonic()-startup_started,3)}
        locations=request(port,'/api/discovery/locations')[1]
        assert locations['active_counts']=={'kobe':18,'osaka':6,'tokyo':6}
        report['destination_count']=sum(locations['active_counts'].values())
        headers=bootstrap(port)
        registered=request(port,'/api/auth/register',dict(invitation_token=invite(),password='synthetic verification passphrase',
            initial_profile=PROFILE,consent_version='synthetic-verification-only'),headers)
        assert registered[0]==200
        username=registered[1]['participant_username'];cookie={'Cookie':registered[2]['set-cookie'].split(';')[0]}
        status,value,_,_=request(port,'/api/auth/csrf',headers=cookie);assert status==200
        participant={**HEADERS,**cookie,'X-CSRF-Token':value['csrf_token']}
        report['phases']['single_registration']=summary([registered])
        def login(h):return request(port,'/api/auth/login',dict(participant_username=username,password='synthetic verification passphrase'),h)
        one=login(bootstrap(port));assert one[0]==200
        report['phases']['single_login']=summary([one])
        reg_headers=[bootstrap(port) for _ in range(15)];tokens=[invite() for _ in range(15)]
        rows=burst(lambda i:request(port,'/api/auth/register',dict(invitation_token=tokens[i],password='synthetic verification passphrase',
            initial_profile=PROFILE,consent_version='synthetic-verification-only'),reg_headers[i]))
        assert any(r[0]==200 for r in rows) and all(r[0] in (200,503) for r in rows)
        report['phases']['registration_burst']=summary(rows)
        login_headers=[bootstrap(port) for _ in range(15)]
        rows=burst(lambda i:login(login_headers[i]));assert any(r[0]==200 for r in rows) and all(r[0] in (200,503) for r in rows)
        report['phases']['login_burst']=summary(rows)
        mixed_headers=[bootstrap(port) for _ in range(5)]
        def mixed(i):
            if i%3==0:return login(mixed_headers[i//3])
            if i%3==1:return request(port,'/api/discovery',dict(mode='registered',origin_id='osaka-umeda',destination_region='osaka',state=STATE,emotion_text=TEXT),participant)
            return request(port,'/api/experiences',dict(client_request_id=str(uuid.uuid4()),current_state=STATE,emotion_text=TEXT),participant)
        rows=burst(mixed)
        assert all(r[0] in (200,503) for r in rows) and all(r[0]==200 for i,r in enumerate(rows) if i%3)
        report['phases']['mixed']=summary(rows)
        body=dict(state=STATE,profile={k:PROFILE[k] for k in ('green_pref','water_pref','open_pref')},max_accept_min=60,emotion_text=TEXT)
        recommendation=request(port,'/api/recommendations',body);assert recommendation[0]==200
        report['phases']['recommendation']=summary([recommendation])
        capacity=request(port,'/api/verification/capacity')[1]
        assert capacity['active']==0 and capacity['peak']<=2 and capacity['text_calls']>0 and capacity['matrix_calls']>0
        report['actual_password_peak']=capacity['peak'];report['mock_provider_calls']={k:capacity[k] for k in ('text_calls','matrix_calls')}
        assert login(bootstrap(port))[0]==request(port,'/api/ready')[0]==200
        report['post_burst_recovery']={'login':200,'ready':200}
        with closing(sqlite3.connect(path)) as db:
            assert db.execute('SELECT count(*) FROM experience_sessions').fetchone()[0]==5
            assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            assert not db.execute('PRAGMA foreign_key_check').fetchall()
            assert TEXT not in '\n'.join(db.iterdump())
            report['database']={'experience_count':5,'schema_revision':db.execute('SELECT version_num FROM alembic_version').fetchone()[0]}
        terminate()
        # Consistent backup/restore and real normal-start restart, same DB/session.
        backup=private/'backup/copy.db';restored=private/'restored/copy.db'
        operation('copy-db','--source',str(path),'--output',str(backup))
        operation('copy-db','--source',str(backup),'--output',str(restored))
        with closing(sqlite3.connect(path)) as a,closing(sqlite3.connect(restored)) as b:
            assert list(a.iterdump())==list(b.iterdump())
        spawn(port,normal=True)
        assert request(port,'/api/profile',headers=cookie)[0]==200  # Original session survives restart.
        assert request(port,'/api/verification/capacity')[0]==404  # Probe is absent from normal production.
        assert request(port,'/api/ready')[0]==login(bootstrap(port))[0]==200
        report['backup_restore_integrity']='ok';report['session_persisted_after_restart']=True
        report['process_peak_rss_bytes']=max(samples) if samples else None
        report['unexpected_errors']=0
        assert not any(p['unexpected_errors'] for p in report['phases'].values())
        assert all(p['latency_max_seconds']<10 for p in report['phases'].values())  # Existing auth frontend timeout.
        if baseline:
            assert samples and max(samples)>0  # Missing process-RSS evidence cannot yield resource PASS.
            after=cgroup();elapsed=time.monotonic()-started
            report['container']={'memory_limit_bytes':after['memory_limit'],'memory_peak_bytes':after['memory_peak'],
                'cpu_quota':after['cpu_quota'],'cpu_usage_seconds':round((after['usage_usec']-baseline['usage_usec'])/1e6,3),
                'cpu_percent_one_core':round((after['usage_usec']-baseline['usage_usec'])/1e6/elapsed*100,2),
                'oom_events':after['oom']-baseline['oom'],'oom_kills':after['oom_kill']-baseline['oom_kill']}
            assert not report['container']['oom_events'] and not report['container']['oom_kills']
            assert after['memory_peak']<448*1024**2  # Retain at least 64 MiB headroom; disabled providers only.
            report.update(result='PASS',linux_resource_verified=True)
        else:report['result']='FUNCTIONAL_ONLY'
        return 0
    except Exception as error:
        report.update(result='FAIL',failure_type=type(error).__name__)
        return 1
    finally:
        stop.set()
        if watcher:watcher.join()
        terminate()
        if log:log.close()
        OUTPUT.write_text(json.dumps(report,indent=2)+'\n')
        print('Verification status: '+report['result']+'; sanitized report: build/render_starter_linux/result.json',flush=True)


if __name__=='__main__':raise SystemExit(main())
