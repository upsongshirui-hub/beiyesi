"""Pytest plugin for verification subprocesses, never imported by the platform."""
from pathlib import Path
import ipaddress
import os
import socket
import sys


def _blocked(path, root, scratch, dir_fd=None):
    if not isinstance(path, (str, bytes, os.PathLike)):
        return False
    try:
        candidate = Path(os.fsdecode(path))
        if not candidate.is_absolute() and isinstance(dir_fd, int) and dir_fd >= 0:
            try:
                candidate = Path(os.readlink(f'/proc/self/fd/{dir_fd}')) / candidate
            except OSError:
                pass
        value = candidate.resolve()
        return value.is_relative_to(root/'backend/data') or (value.name.startswith('.env') and value.name!='.env.example' and not value.is_relative_to(scratch))
    except (ValueError, OSError):
        return False


def pytest_configure(config):
    if os.environ.get('JINKE_VERIFY_OFFLINE')!='1':
        raise RuntimeError('Verification requires the isolated runner environment.')
    # Tests may deliberately clear os.environ to exercise startup defaults.
    # Capture the protected paths once; clearing environment must not disable
    # the guard or cause unrelated file operations to fail with a KeyError.
    root=Path(os.environ['JINKE_VERIFY_PROJECT']).resolve()
    scratch=Path(os.environ['JINKE_VERIFY_SCRATCH']).resolve()
    def audit(event, args):
        if event=='open' and _blocked(args[0], root, scratch):
            raise PermissionError('Verification cannot open production data or environment files.')
        if event in {'os.remove','os.rmdir'}:
            dir_fd = args[1] if len(args) > 1 else None
            if _blocked(args[0], root, scratch, dir_fd=dir_fd):
                raise PermissionError('Verification cannot modify production data.')
        elif event=='os.mkdir':
            dir_fd = args[2] if len(args) > 2 else None
            if _blocked(args[0], root, scratch, dir_fd=dir_fd):
                raise PermissionError('Verification cannot modify production data.')
        elif event=='os.rename':
            src_fd = args[2] if len(args) > 2 else None
            dst_fd = args[3] if len(args) > 3 else None
            if _blocked(args[0], root, scratch, dir_fd=src_fd) or _blocked(args[1], root, scratch, dir_fd=dst_fd):
                raise PermissionError('Verification cannot modify production data.')
        if event=='sqlite3.connect' and _blocked(args[0], root, scratch):
            raise PermissionError('Verification cannot connect to the production database.')
    sys.addaudithook(audit)
    def permitted(address):
        if isinstance(address, tuple):
            host,port=address[:2]
            try:
                local=ipaddress.ip_address(host).is_loopback
            except ValueError:
                local=host=='localhost'
            if not local or port in {8000,8010}:
                raise PermissionError('Verification network access is limited to isolated loopback servers.')
        else:
            raise PermissionError('Verification sockets must use isolated loopback servers.')
    for method in ['connect','connect_ex']:
        original=getattr(socket.socket,method)
        def guarded(sock,address,_original=original):
            permitted(address)
            return _original(sock,address)
        setattr(socket.socket,method,guarded)
