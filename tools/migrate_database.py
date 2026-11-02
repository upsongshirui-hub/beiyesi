"""Check a stopped private snapshot; apply only to an empty PostgreSQL target."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'backend'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True, help='Consistent SQLite snapshot, opened read-only')
    parser.add_argument('--data-root', type=Path, required=True, help='Matching private backend/data snapshot directory')
    parser.add_argument('--target-env', default='BAYES_MIGRATION_TARGET_URL', help='Environment variable containing the target URL')
    parser.add_argument('--apply', action='store_true', help='Create schema and copy records into empty PostgreSQL')
    parser.add_argument('--confirm-stopped', action='store_true', help='Operator confirms web/workers stopped and snapshot complete')
    args = parser.parse_args(argv)
    from app.database_transfer import TransferError, readonly_source, source_plan, transfer
    engine = None
    try:
        if args.apply and not args.confirm_stopped:
            raise TransferError('执行迁移前必须停止网页与执行器、完整备份，并显式提供 --confirm-stopped')
        with readonly_source(args.source) as source:
            if args.apply:
                from sqlalchemy import create_engine
                from sqlalchemy.engine import make_url
                target = os.getenv(args.target_env, '')
                if not target or make_url(target).get_backend_name() != 'postgresql':
                    raise TransferError('目标环境变量必须指向独立的空 PostgreSQL 数据库')
                engine = create_engine(target, hide_parameters=True)
                report = transfer(source, engine, args.data_root)
            else:
                _, report = source_plan(source, args.data_root)
        print(json.dumps({'passed':True, **report}, ensure_ascii=False, indent=2))
        return 0
    except TransferError as error:
        print(json.dumps({'passed':False,'error':str(error)}, ensure_ascii=False))
        return 1
    except Exception:
        print(json.dumps({'passed':False,'error':'迁移检查失败；请检查快照、路径、配置与权限。未输出数据库内容或连接信息。'}, ensure_ascii=False))
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == '__main__':
    raise SystemExit(main())
