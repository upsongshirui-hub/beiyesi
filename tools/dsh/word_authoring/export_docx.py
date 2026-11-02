"""Read-only DOCX -> real PDF. Each LibreOffice export owns its profile."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import signal
import tempfile
from runtime_options import renderer_choice, libreoffice_path, libreoffice_math_installed


def run_converter(args, **kwargs):
    if os.name=='nt':
        return subprocess.run(args, **kwargs)
    timeout=kwargs.pop('timeout')
    kwargs.pop('capture_output',None)
    process=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True,**kwargs)
    def stop(*_):
        try: os.killpg(process.pid,signal.SIGKILL)
        except ProcessLookupError: pass
    def interrupted(signum,_frame):
        stop()
        raise SystemExit(128+signum)
    handlers={sig:signal.signal(sig,interrupted) for sig in (signal.SIGTERM,signal.SIGINT)}
    try:
        stdout,stderr=process.communicate(timeout=timeout)
        return subprocess.CompletedProcess(args,process.returncode,stdout,stderr)
    except subprocess.TimeoutExpired:
        stop();process.communicate()
        raise
    finally:
        for sig,handler in handlers.items():signal.signal(sig,handler)


def export(source, pdf, *, timeout=150):
    source, pdf = Path(source).resolve(), Path(pdf).resolve()
    if source.suffix.lower()!='.docx' or not source.is_file():
        raise ValueError('Source must be an existing DOCX')
    if pdf.exists():
        raise ValueError('Refusing to reuse an existing PDF')
    pdf.parent.mkdir(parents=True, exist_ok=True)
    original = hashlib.sha256(source.read_bytes()).hexdigest()
    renderer = renderer_choice()
    result = {'exported': False, 'renderer': renderer}
    try:
        if renderer=='word':
            if os.name!='nt':
                return {**result,'error':'Microsoft Word COM requires Windows'}
            proc=run_converter(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass',
                '-File',str(Path(__file__).with_name('render_word.ps1')),
                '-SourcePath',str(source),'-PdfPath',str(pdf)],capture_output=True,text=True,encoding='utf-8',timeout=timeout)
            result.update(json.loads(proc.stdout.strip()))
            if proc.returncode: result.update(exported=False,error=result.get('error','Word export failed'))
        else:
            binary=libreoffice_path()
            if not binary:
                return {**result,'error':'LibreOffice Writer executable is missing'}
            if not libreoffice_math_installed(binary):
                return {**result,'error':'LibreOffice Math is missing; Writer alone can silently omit native Word formulas'}
            # Conversion reads a private copy; no existing office session/profile,
            # source sidecar or shared output name can be used accidentally.
            with tempfile.TemporaryDirectory(prefix='.lo-export-',dir=pdf.parent) as directory:
                private=Path(directory)
                profile=private/'profile'; profile.mkdir()
                (profile/'user').mkdir()
                (profile/'user/registrymodifications.xcu').write_text(
                    '<?xml version="1.0"?><oor:items xmlns:oor="http://openoffice.org/2001/registry">'
                    '<item oor:path="/org.openoffice.Office.Common/Security/Scripting">'
                    '<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>'
                    '</oor:items>',encoding='utf-8')
                copied=private/'document.docx'; shutil.copyfile(source,copied)
                generated=private/'pdf'; generated.mkdir()
                proc=run_converter([binary,'-env:UserInstallation='+profile.as_uri(),'--headless',
                    '--norestore','--nodefault','--nofirststartwizard','--convert-to','pdf:writer_pdf_Export',
                    '--outdir',str(generated),str(copied)],cwd=private,capture_output=True,
                    text=True,encoding='utf-8',errors='replace',timeout=timeout)
                candidate=generated/'document.pdf'
                valid=not proc.returncode and candidate.is_file() and candidate.read_bytes().startswith(b'%PDF-')
                if valid:
                    shutil.copyfile(candidate,pdf)
                    result.update(exported=True,renderer='LibreOffice Writer',isolated_profile=True)
                else:
                    result.update(error='LibreOffice did not produce a valid PDF',exit_code=proc.returncode,
                                  diagnostics=(proc.stderr or proc.stdout)[-4000:])
        if result.get('exported'):
            if not pdf.is_file() or not pdf.read_bytes().startswith(b'%PDF-'):
                result.update(exported=False,error='Renderer reported success without a valid PDF')
            else: result['pdf']=str(pdf)
    except (OSError,ValueError,subprocess.TimeoutExpired) as error:
        result.update(exported=False,error=str(error))
    finally:
        if hashlib.sha256(source.read_bytes()).hexdigest()!=original:
            raise RuntimeError('Source DOCX changed during export')
    return {**result,'source_sha256':original}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source'); parser.add_argument('pdf')
    args=parser.parse_args()
    print(json.dumps(export(args.source,args.pdf),ensure_ascii=False))
