"""Offline private data backup, verification and restore into a new directory."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'backend'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='operation', required=True)
    for operation in ('backup','verify','restore','check-restored'):
        command = commands.add_parser(operation)
        if operation == 'backup':
            command.add_argument('--data-root', type=Path, required=True)
            command.add_argument('--output', type=Path)
            command.add_argument('--database-env', default='BAYES_BACKUP_DATABASE_URL')
        else:
            command.add_argument('--archive', type=Path, required=True)
        if operation in {'restore','check-restored'}:
            command.add_argument('--destination', type=Path, required=True)
            command.add_argument('--target-env', help='Optional existing empty PostgreSQL target; URL stays out of command arguments')
        if operation in {'backup','restore'}:
            command.add_argument('--apply', action='store_true')
            command.add_argument('--confirm-stopped', action='store_true')
        if operation != 'backup':
            command.add_argument('--max-bytes', type=int, default=100*1024**3, help='Maximum total uncompressed archive bytes')
    args = parser.parse_args(argv)
    from app.database_transfer import TransferError
    from app import site_archive as site
    try:
        if getattr(args, 'apply', False) and not args.confirm_stopped:
            raise TransferError('写入需先停止全部写入进程并提供 --apply --confirm-stopped')
        if getattr(args, 'max_bytes', 1) <= 0:
            raise TransferError('展开大小上限必须为正整数')
        if args.operation == 'backup':
            url = os.getenv(args.database_env, '')
            if not url or args.apply and args.output is None:
                raise TransferError('需要数据库环境变量；实际备份还需 --output 新私有归档文件')
            result = site.backup(url, args.data_root, output=args.output, apply=args.apply)
        elif args.operation == 'verify':
            result = site.verify(args.archive, max_bytes=args.max_bytes)
        else:
            url = os.getenv(args.target_env, '') if args.target_env else None
            if args.target_env and not url:
                raise TransferError('目标数据库环境变量为空')
            if args.operation == 'restore':
                result = site.restore(args.archive, args.destination, target_url=url, apply=args.apply, max_bytes=args.max_bytes)
            else:
                result = site.check_restored(args.archive, args.destination, target_url=url, max_bytes=args.max_bytes)
        print(json.dumps({'passed':True, **result}, ensure_ascii=False, indent=2))
        return 0
    except TransferError as error:
        print(json.dumps({'passed':False, 'error':str(error)}, ensure_ascii=False))
        return 1
    except Exception:
        print(json.dumps({'passed':False, 'error':'备份或恢复未确认成功；请核对路径、权限、停止状态及目标数据库。未输出记录或连接凭据。'}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
