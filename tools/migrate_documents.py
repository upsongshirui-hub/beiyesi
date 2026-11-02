"""Check/import stopped JSON document metadata; never starts the application."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'backend'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', type=Path, required=True)
    parser.add_argument('--database-env', default='BAYES_DOCUMENT_DATABASE_URL')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--confirm-stopped', action='store_true')
    args = parser.parse_args(argv)
    from app.database_transfer import TransferError
    from app.document_transfer import apply, check
    from sqlalchemy import create_engine, event
    engine = None
    try:
        if args.apply and not args.confirm_stopped:
            raise TransferError('请停止网页与执行器并备份，写入需 --apply --confirm-stopped')
        url = os.getenv(args.database_env, '')
        from sqlalchemy.engine import make_url
        parsed = make_url(url)
        if parsed.get_backend_name() not in {'sqlite', 'postgresql'}:
            raise TransferError('仅支持匹配的 SQLite 或 PostgreSQL 业务数据库')
        if parsed.get_backend_name() == 'sqlite':
            # A typo must never silently create a new empty database.
            if not parsed.database or not Path(parsed.database).is_file() or parsed.query:
                raise TransferError('SQLite 必须指向现有数据库文件，且不含 URI 参数')
            if not args.apply:
                import sqlite3
                path = Path(parsed.database).resolve()
                engine = create_engine('sqlite://', creator=lambda:sqlite3.connect(path.as_uri()+'?mode=ro', uri=True))
        engine = engine or create_engine(url, hide_parameters=True)
        if engine.dialect.name == 'sqlite':
            @event.listens_for(engine, 'connect')
            def configure(dbapi, _):
                dbapi.execute('PRAGMA foreign_keys=ON')
        report = apply(engine, args.data_root) if args.apply else check(engine, args.data_root)
        print(json.dumps({'passed':True, **report}, ensure_ascii=False, indent=2))
        return 0
    except TransferError as error:
        print(json.dumps({'passed':False, 'error':str(error)}, ensure_ascii=False))
        return 1
    except Exception:
        print(json.dumps({'passed':False, 'error':'文档迁移检查失败；请检查数据库、目录和权限。未输出业务内容或连接凭据。'}, ensure_ascii=False))
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == '__main__':
    raise SystemExit(main())
