"""Configuration errors fail before rendering; export evidence follows actual PDF."""
import importlib.util
from pathlib import Path
import sys
import os
import subprocess
import time
from types import SimpleNamespace

import pytest

HELPER = Path(__file__).resolve().parents[2]/'tools/dsh/word_authoring'
spec=importlib.util.spec_from_file_location('runtime_options',HELPER/'runtime_options.py')
options=importlib.util.module_from_spec(spec); spec.loader.exec_module(options)
sys.modules.setdefault('runtime_options',options)
spec=importlib.util.spec_from_file_location('export_docx',HELPER/'export_docx.py')
exporter=importlib.util.module_from_spec(spec); spec.loader.exec_module(exporter)


def test_platform_defaults_and_explicit_invalid_settings(tmp_path):
    assert options.renderer_choice({},'win32')=='word'
    assert options.renderer_choice({},'linux')=='libreoffice'
    assert options.browser_options({},'win32')=={'channel':'msedge'}
    assert options.browser_options({},'linux')=={}
    assert options.python_path(tmp_path,{},'linux')==tmp_path/'.venv/bin/python'
    for fn,env in [(options.renderer_choice,{'JINKE_WORD_RENDERER':'fake'}),
                   (options.browser_options,{'JINKE_WORD_BROWSER':'relative-browser'}),
                   (options.browser_options,{'JINKE_WORD_BROWSER_CHANNEL':'fake'}),
                   (options.libreoffice_path,{'JINKE_LIBREOFFICE_BIN':'relative/soffice'})]:
        with pytest.raises(ValueError): fn(env)
    with pytest.raises(ValueError):options.python_path(tmp_path,{'JINKE_WORD_PYTHON':'relative-python'})
    binary=tmp_path/'program/soffice'
    binary.parent.mkdir();binary.write_text('synthetic executable')
    assert not options.libreoffice_math_installed(binary)
    registry=tmp_path/'share/.registry/math.xcd'
    registry.parent.mkdir(parents=True);registry.write_text('synthetic registration')
    assert options.libreoffice_math_installed(binary)


def test_lo_exports_readonly_copy_with_unique_profile_and_no_stale_success(tmp_path,monkeypatch):
    monkeypatch.setenv('JINKE_WORD_RENDERER','libreoffice')
    monkeypatch.setattr(exporter,'libreoffice_path',lambda:'synthetic-soffice')
    monkeypatch.setattr(exporter,'libreoffice_math_installed',lambda binary:True)
    source=tmp_path/'source.docx'; source.write_bytes(b'unchanged synthetic source')
    profiles=[]
    def convert(args,**kwargs):
        profile=next(x for x in args if x.startswith('-env:UserInstallation='))
        profiles.append(profile)
        copied=Path(args[-1]); assert copied!=source and copied.read_bytes()==source.read_bytes()
        config=copied.parent/'profile/user/registrymodifications.xcu'
        assert 'MacroSecurityLevel' in config.read_text() and '<value>3</value>' in config.read_text()
        target=Path(args[args.index('--outdir')+1])/'document.pdf'
        target.write_bytes(b'%PDF-1.7\nSynthetic output')
        return SimpleNamespace(returncode=0,stdout='converted',stderr='')
    monkeypatch.setattr(exporter,'run_converter',convert)
    for name in ('first.pdf','second.pdf'):
        report=exporter.export(source,tmp_path/name)
        assert report['exported'] and report['isolated_profile']
    assert len(set(profiles))==2 and source.read_bytes()==b'unchanged synthetic source'
    with pytest.raises(ValueError):exporter.export(source,tmp_path/'first.pdf')
    assert not list(tmp_path.glob('.lo-export-*'))


def test_failed_export_cannot_pass_by_exit_code_or_log(tmp_path,monkeypatch):
    monkeypatch.setenv('JINKE_WORD_RENDERER','libreoffice')
    monkeypatch.setattr(exporter,'libreoffice_path',lambda:'synthetic-soffice')
    monkeypatch.setattr(exporter,'libreoffice_math_installed',lambda binary:True)
    source=tmp_path/'source.docx';source.write_bytes(b'fixed')
    monkeypatch.setattr(exporter,'run_converter',lambda *args,**kw:SimpleNamespace(returncode=0,stdout='success',stderr=''))
    report=exporter.export(source,tmp_path/'missing.pdf')
    assert not report['exported'] and not (tmp_path/'missing.pdf').exists()
    monkeypatch.setattr(exporter,'libreoffice_path',lambda:None)
    assert not exporter.export(source,tmp_path/'absent.pdf')['exported']
    monkeypatch.setattr(exporter,'libreoffice_path',lambda:'synthetic-soffice')
    monkeypatch.setattr(exporter,'libreoffice_math_installed',lambda binary:False)
    missing_math=exporter.export(source,tmp_path/'no-math.pdf')
    assert not missing_math['exported'] and 'Math' in missing_math['error']


@pytest.mark.skipif(os.name=='nt',reason='POSIX office process group cleanup')
def test_converter_timeout_kills_its_process_group(tmp_path):
    script=tmp_path/'synthetic_converter.py'
    pid=tmp_path/'child.pid'
    script.write_text('import subprocess,sys,time\nfrom pathlib import Path\n'
        'child=subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"])\n'
        f'Path({str(pid)!r}).write_text(str(child.pid))\n'
        'time.sleep(60)\n',encoding='utf-8')
    with pytest.raises(subprocess.TimeoutExpired):
        exporter.run_converter([sys.executable,str(script)],capture_output=True,text=True,encoding='utf-8',timeout=1)
    child_pid=int(pid.read_text())
    for _ in range(30):
        status=Path(f'/proc/{child_pid}/status')
        try:
            if '\nState:\tZ' in status.read_text():break
        except FileNotFoundError:
            break  # The kernel reaped the child before reading its status.
        time.sleep(.05)
    else:pytest.fail('Timed-out converter left its child running')
