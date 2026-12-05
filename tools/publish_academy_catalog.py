"""Publish the reviewed academy JSON to an empty catalog in the existing tenant."""
import argparse
from pathlib import Path
import sys

from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.config import Settings
from app.core import AppError
from app.env_compat import migrate_legacy_database
from app.models import AcademyLibrary, AcademyLibraryDraft, Tenant
from xueyuan.guanli import Catalog, catalog_assets, revision, snapshot, validate_links


def install(session, tenant_id, content):
    tenant = session.scalar(select(Tenant).where(Tenant.id == tenant_id).with_for_update())
    if tenant is None:
        raise ValueError("目标租户不存在。请使用平台当前的 DATABASE_URL 和 TENANT_ID。")
    tenant_id = tenant.id
    current = session.get(AcademyLibrary, tenant_id)
    target = revision(content)
    if current and target == revision(snapshot(current)):
        return False
    draft = session.get(AcademyLibraryDraft, tenant_id)
    if draft and target != revision(Catalog.model_validate(draft.content)):
        raise ValueError("该租户已有学苑草稿。请先在学苑内容管理核对后再发布。")
    if current and revision(snapshot(current)) != revision(Catalog()):
        raise ValueError("该租户已有学苑目录。请通过学苑内容管理核对首发目录后再发布。")

    validate_links(content)
    catalog_assets(session, tenant_id, content)
    session.merge(AcademyLibrary(tenant_id=tenant_id, **content.model_dump()))
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    arguments = parser.parse_args()
    config = Settings()
    engine = create_engine(migrate_legacy_database(config.database_url))
    try:
        content = Catalog.model_validate_json(arguments.catalog.read_bytes())
        with Session(engine) as session, session.begin():
            if engine.dialect.name == "sqlite":
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            installed = install(session, config.tenant_id, content)
    except AppError as error:
        parser.exit(1, error.message + "\n")
    except (ValueError, OSError) as error:
        parser.exit(1, str(error) + "\n")
    except SQLAlchemyError:
        parser.exit(1, "无法更新学苑目录。请检查目标数据库连接和 Alembic 迁移状态。\n")
    finally:
        engine.dispose()
    action = "目录已发布" if installed else "该版本目录已存在"
    print(f"{action}。{len(content.scholars)} 位学者，{len(content.works)} 条书目，{len(content.graph.nodes)} 个知识点。")


if __name__ == "__main__":
    main()
