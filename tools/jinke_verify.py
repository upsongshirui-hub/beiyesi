"""Project-specific, offline verification entry point. Does not launch the platform."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import fnmatch
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

ROOT=Path(__file__).resolve().parents[1]
MANIFEST=ROOT/'tools/verification/manifest.json'


def emit(value):
    print(json.dumps(value,ensure_ascii=False,indent=2),flush=True)


def catalog():
    result=json.loads(MANIFEST.read_text(encoding='utf-8'))
    if result['schema_version']!=1:
        raise ValueError('Unsupported verification manifest version.')
    for feature in result['features'].values():
        for name in [feature['map'],*feature['unit'],*feature['api']]:
            if not (ROOT/name).is_file():
                raise ValueError('Missing mapped file: '+name)
        if feature['browser'] and feature.get('browser_harness') not in {'authenticated','component'}:
            raise ValueError('Browser coverage must name an authenticated or component harness.')
    return result


def git(*args):
    result=subprocess.run(['git','-c','core.quotepath=false',*args],cwd=ROOT,capture_output=True,text=True,encoding='utf-8')
    if result.returncode:
        raise ValueError('Git check failed: '+result.stderr.strip())
    return result.stdout.strip()


def selection(args,manifest):
    names=list(manifest['features']) if 'all' in (args.feature or []) else list(args.feature or [])
    unknown=set(names)-manifest['features'].keys()
    if unknown:
        raise ValueError('Unknown feature: '+', '.join(sorted(unknown)))
    paths=[path.replace('\\','/').removeprefix('./') for path in (args.files or [])]
    unmapped=[]
    for path in paths:
        matched=[]
        if any(fnmatch.fnmatchcase(path,p) for p in manifest['shared_paths']):
            matched=list(manifest['features'])
        else:
            matched=[name for name,item in manifest['features'].items() if any(fnmatch.fnmatchcase(path,p) for p in item['paths'])]
        if not matched:
            unmapped.append(path)
        names.extend(matched)
    return list(dict.fromkeys(names)),unmapped


def doctor(manifest):
    issues=[]
    node=shutil.which('node')
    if not node:
        issues.append('Node.js is unavailable.')
    else:
        version=subprocess.check_output([node,'--version'],text=True).strip()
        parts=tuple(int(v) for v in version.lstrip('v').split('.')[:3])
        if parts<(24,12,0):
            issues.append('Node.js >=24.12.0 required.')
    missing=[name for name in ['pytest','fastapi','sqlalchemy','httpx','playwright'] if importlib.util.find_spec(name) is None]
    if missing:
        issues.append('Missing Python packages: '+', '.join(missing))
    try:
        head=git('rev-parse','HEAD')
        for path in ['backend/data/jinke.db','backend/.env','node_modules/check','.venv/check','artifacts/check']:
            result=subprocess.run(['git','check-ignore','-q',path],cwd=ROOT)
            if result.returncode:
                issues.append('Sensitive/generated path is not ignored: '+path)
        tracked=git('ls-files').splitlines()
        if any(path.startswith('backend/data/') or (Path(path).name.startswith('.env') and Path(path).name!='.env.example') for path in tracked):
            issues.append('Sensitive files are tracked.')
    except (ValueError,OSError) as error:
        head=None;issues.append(str(error))
    return {'passed':not issues,'project':str(ROOT),'python':sys.version.split()[0],
      'node':version if node else None,'source_head':head,'features':list(manifest['features']),
      'issues':issues,'production_service_touched':False,
      'note':'Read-only prerequisite check; browser installation is proven only by running the browser layer.'}


def output_directory(value):
    path=(Path(value) if value else ROOT/'artifacts/verification'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])).resolve()
    if path==ROOT or (path.is_relative_to(ROOT) and not path.is_relative_to((ROOT/'artifacts/verification').resolve())):
        raise ValueError('Evidence output must not be a production/source/dependency directory.')
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise ValueError('Evidence output already contains files; choose a fresh directory.')
    path.mkdir(parents=True,exist_ok=True)
    return path


def environment(scratch):
    env={key:value for key,value in os.environ.items() if not any(word in key.upper() for word in ['API_KEY','TOKEN','SECRET','PASSWORD','CREDENTIAL','AUTHORIZATION'])}
    env.update(PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1',PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',
      PYTHONPATH=os.pathsep.join([str(ROOT),str(ROOT/'backend'),str(ROOT/'backend/tests')]),
      DATABASE_URL='sqlite:///'+(scratch/'isolated.db').as_posix(),
      QMD_STORAGE_DIR=str(scratch/'materials'),MEDIA_STORAGE_DIR=str(scratch/'media'),OCR_QUEUE_DIR=str(scratch/'ocr'),
      JINKE_VERIFY_PROJECT=str(ROOT),JINKE_VERIFY_OFFLINE='1',JINKE_MODEL_TRANSPORT='api',JINKE_MEDIA_TRANSPORT='api',JINKE_TOOL_TRANSPORT='direct',
      JINKE_VERIFY_SCRATCH=str(scratch),CREDENTIALS_PATH=str(scratch/'no-credentials.json'),NODE_OPTIONS='',
      TEMP=str(scratch),TMP=str(scratch))
    return env


def source_snapshot(output):
    names=git('ls-files','--cached','--others','--exclude-standard').splitlines()
    return {name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in names
      if (ROOT/name).is_file() and not (ROOT/name).resolve().is_relative_to(output.resolve())}


def execute(command,env,log,timeout):
    """Stop the exact verification process tree on timeout, including its browsers."""
    options={'creationflags':subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=='nt' else {'start_new_session':True}
    with log.open('w',encoding='utf-8') as stream:
        process=subprocess.Popen(command,cwd=ROOT,env=env,stdout=stream,stderr=subprocess.STDOUT,**options)
        try:
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            if os.name=='nt':
                subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],stdout=stream,stderr=subprocess.STDOUT)
            else:
                import signal
                os.killpg(process.pid,signal.SIGKILL)
            process.wait()
            stream.write('\nVerification exceeded its timeout; its process tree was stopped.\n')
            return 124


def run(args,manifest,names,unmapped):
    if not names:
        raise ValueError('Choose --feature or mapped --files.')
    if unmapped:
        raise ValueError('Unmapped changed paths require a feature-map update: '+', '.join(unmapped))
    output=output_directory(args.output)
    layers=['unit','api','browser'] if args.layer=='all' else [args.layer]
    report={'schema_version':1,'passed':False,'features':names,'layers':layers,'source_head':git('rev-parse','HEAD'),
      'evidence':str(output),'checks':[],'limitations':[],'production_service_touched':False}
    before=source_snapshot(output)
    (output/'source-before.json').write_text(json.dumps(before,ensure_ascii=False,indent=2),encoding='utf-8')
    (output/'changes-before.diff').write_text(git('diff','HEAD','--'),encoding='utf-8')
    failed=False
    with tempfile.TemporaryDirectory(prefix='jinke-verification-') as temporary:
        scratch=Path(temporary);env=environment(scratch)
        for layer in layers:
            report['limitations'].append(manifest['limitations'][layer])
            if layer=='browser':
                jobs=[]
                for name in names:
                    feature=manifest['features'][name]
                    if feature['browser']:
                        helper='auth_browser_smoke.py' if feature['browser_harness']=='authenticated' else 'browser_smoke.py'
                        jobs.append((name,[sys.executable,'-B',str(ROOT/'tools/verification'/helper),'--feature',name,'--output',str(output/('browser-'+name))]))
                for name in names:
                    if not manifest['features'][name]['browser']:
                        report['checks'].append({'layer':'browser','feature':name,'status':'not_implemented','reason':'No mapped browser journey; unit/API checks do not imply UI coverage.'})
                        failed=True
            else:
                files=list(dict.fromkeys(path for name in names for path in manifest['features'][name][layer]))
                if not files:
                    report['checks'].append({'layer':layer,'feature':'selected','status':'not_implemented',
                                            'reason':'No mapped checks for this layer; no command was executed.'})
                    failed=True
                    continue
                command=[shutil.which('node') or 'node','--import',(ROOT/'tools/verification/offline_node.mjs').as_uri(),'--test',*files] if layer=='unit' else [sys.executable,'-B','-m','pytest','-p','tools.verification.offline_guard','-p','no:cacheprovider','--basetemp',str(scratch/'pytest'),'-q',*files]
                jobs=[('selected',command)]
            for name,command in jobs:
                log=output/(layer+'-'+name+'.log')
                started=time.monotonic()
                print('Running '+layer+': '+name,flush=True)
                try:
                    code=execute(command,env,log,args.timeout)
                except OSError as error:
                    with log.open('a',encoding='utf-8') as stream:
                        stream.write(str(error)+'\n')
                    code=127
                row={'layer':layer,'feature':name,'status':'passed' if code==0 else 'failed','exit_code':code,
                  'seconds':round(time.monotonic()-started,2),'log':str(log),'command':command}
                report['checks'].append(row)
                failed|=code!=0
    after=source_snapshot(output)
    changed=sorted(name for name in before.keys()|after.keys() if before.get(name)!=after.get(name))
    report['source_integrity']={'passed':not changed,'modified_by_checks':changed}
    report['passed']=not failed and not changed
    (output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    emit(report)
    return 0 if report['passed'] else 1


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    commands.add_parser('doctor')
    for name in ['plan','run']:
        sub=commands.add_parser(name)
        sub.add_argument('--feature',action='append',default=[],help='feature ID, repeatable; all selects the five core flows')
        sub.add_argument('--files',nargs='*',default=[])
        if name=='run':
            sub.add_argument('--layer',choices=['unit','api','browser','all'],default='unit')
            sub.add_argument('--output')
            sub.add_argument('--timeout',type=int,default=300)
    scope=commands.add_parser('scope')
    scope.add_argument('--base',default='HEAD')
    scope.add_argument('--allow',action='append',required=True,help='authorized repository-relative glob, repeatable')
    args=parser.parse_args()
    try:
        manifest=catalog()
        if args.command=='doctor':
            report=doctor(manifest);emit(report);return 0 if report['passed'] else 1
        if args.command=='scope':
            paths=git('diff','--name-only',args.base,'--').splitlines()+git('ls-files','--others','--exclude-standard').splitlines()
            unexpected=[path for path in dict.fromkeys(paths) if not any(fnmatch.fnmatchcase(path,p) for p in args.allow)]
            emit({'passed':not unexpected,'changed_paths':list(dict.fromkeys(paths)),'outside_authorized_scope':unexpected})
            return 0 if not unexpected else 1
        names,unmapped=selection(args,manifest)
        if args.command=='plan':
            emit({'features':{name:manifest['features'][name] for name in names},'unmapped_paths':unmapped,'limitations':manifest['limitations']})
            return 0 if names and not unmapped else 1
        return run(args,manifest,names,unmapped)
    except (ValueError,OSError,KeyError) as error:
        emit({'passed':False,'error':str(error)});return 2


if __name__=='__main__':
    raise SystemExit(main())
