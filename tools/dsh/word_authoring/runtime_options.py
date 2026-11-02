"""Service-controlled runtime choices, shared by diagnostics and local tools."""
from pathlib import Path
import os
import shutil
import sys


def python_path(root, env=None, platform=None):
    env = os.environ if env is None else env
    platform = sys.platform if platform is None else platform
    value = env.get('JINKE_WORD_PYTHON')
    path = Path(value) if value else Path(root)/'.venv'/('Scripts/python.exe' if platform=='win32' else 'bin/python')
    if not path.is_absolute():
        raise ValueError('JINKE_WORD_PYTHON must be an absolute executable path')
    return path


def browser_options(env=None, platform=None):
    env = os.environ if env is None else env
    platform = sys.platform if platform is None else platform
    executable = env.get('JINKE_WORD_BROWSER', '').strip()
    if executable:
        if not Path(executable).is_absolute():
            raise ValueError('JINKE_WORD_BROWSER must be an absolute executable path')
        return {'executable_path': executable}
    channel = env.get('JINKE_WORD_BROWSER_CHANNEL', '').strip() or ('msedge' if platform=='win32' else 'chromium')
    if channel not in ('chromium', 'msedge', 'chrome'):
        raise ValueError('JINKE_WORD_BROWSER_CHANNEL must be chromium, msedge or chrome')
    return {} if channel=='chromium' else {'channel': channel}


def renderer_choice(env=None, platform=None):
    env = os.environ if env is None else env
    platform = sys.platform if platform is None else platform
    value = env.get('JINKE_WORD_RENDERER', 'auto').strip() or 'auto'
    if value not in ('auto','word','libreoffice'):
        raise ValueError('JINKE_WORD_RENDERER must be auto, word or libreoffice')
    return ('word' if platform=='win32' else 'libreoffice') if value=='auto' else value


def libreoffice_path(env=None):
    env = os.environ if env is None else env
    value = env.get('JINKE_LIBREOFFICE_BIN', '').strip()
    if value:
        path = Path(value)
        if not path.is_absolute():
            raise ValueError('JINKE_LIBREOFFICE_BIN must be an absolute executable path')
        return str(path) if path.is_file() and os.access(path, os.X_OK) else None
    return shutil.which('libreoffice') or shutil.which('soffice')


def libreoffice_math_installed(binary):
    if not binary: return False
    root=Path(binary).resolve().parent.parent
    return any((root/relative).is_file() for relative in
               ('share/registry/math.xcd','share/.registry/math.xcd','Resources/registry/math.xcd'))
