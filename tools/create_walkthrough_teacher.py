"""为隔离验收库显式准备教师账号，不提供默认账号或密码。

设置 JINKE_WALKTHROUGH_DATABASE_URL、JINKE_WALKTHROUGH_LOGIN、
JINKE_WALKTHROUGH_PHONE、JINKE_WALKTHROUGH_PASSWORD 后执行。
仅用于合成验收数据库；--delete 删除显式选定的验收账号。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.security import hash_password  # noqa: E402
from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

PHONE = ""
LOGIN_NAME = ""
PASSWORD = ""
DISPLAY_NAME = "走查教师"


def role_models(models) -> list:
    """有 role + user_id 两列的表就是角色表（不靠表名猜）。"""
    found = []
    for value in vars(models).values():
        if not isinstance(value, type) or not hasattr(value, "__table__"):
            continue
        names = {column.name for column in value.__table__.columns}
        if {"role", "user_id"} <= names:
            found.append(value)
    return found


def required_columns(model) -> list:
    return [column.name for column in model.__table__.columns
            if not column.nullable and column.default is None and column.server_default is None]


def fill_required(row, model, *, tenant_id: str, user_id: str | None) -> None:
    for column in model.__table__.columns:
        if column.nullable or column.default is not None or column.server_default is not None:
            continue
        name = column.name
        if name == "tenant_id":
            setattr(row, name, tenant_id)
        elif name == "user_id" and user_id:
            setattr(row, name, user_id)
        elif name == "role":
            setattr(row, name, "teacher")
        elif name in {"phone", "student_number"}:
            setattr(row, name, PHONE)
        elif name == "display_name":
            setattr(row, name, DISPLAY_NAME)
        elif name in {"login_name", "username", "name"}:
            setattr(row, name, LOGIN_NAME)
        elif name in {"status", "state"}:
            setattr(row, name, "active")
        elif column.type.python_type is str:
            setattr(row, name, DISPLAY_NAME)


def main() -> int:
    global PHONE, LOGIN_NAME, PASSWORD
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delete", action="store_true")
    parser.add_argument("--database-url", default=os.getenv("JINKE_WALKTHROUGH_DATABASE_URL"))
    parser.add_argument("--login-name", default=os.getenv("JINKE_WALKTHROUGH_LOGIN"))
    parser.add_argument("--phone", default=os.getenv("JINKE_WALKTHROUGH_PHONE"))
    args = parser.parse_args()
    PASSWORD = os.getenv("JINKE_WALKTHROUGH_PASSWORD", "")
    if not args.database_url or not args.login_name or (not args.delete and (not args.phone or not PASSWORD)):
        parser.error("须明确指定验收 DATABASE_URL、LOGIN；创建时还需 PHONE、PASSWORD（JINKE_WALKTHROUGH_* 环境变量）。")
    LOGIN_NAME, PHONE = args.login_name, args.phone or ""

    settings = Settings()
    tenant_id = settings.tenant_id
    engine = create_engine(args.database_url)

    from app import models  # noqa: PLC0415 - 先加载配置再拿模型

    accounts = models.UserAccount
    roles = role_models(models)
    print("账号表：", accounts.__tablename__, "| 角色表：", [m.__tablename__ for m in roles])
    print("账号表必填字段：", required_columns(accounts))
    for model in roles:
        print(f"  {model.__tablename__} 必填字段：", required_columns(model))

    with Session(engine) as session:
        account = session.execute(select(accounts).where(
            accounts.tenant_id == tenant_id, accounts.login_name == LOGIN_NAME)).scalar_one_or_none()

        if args.delete:
            if account is None:
                print("没有走查账号，无需删除。")
                return 0
            for model in roles:
                for row in session.execute(select(model).where(model.user_id == account.id)).scalars():
                    session.delete(row)
            session.delete(account)
            session.commit()
            print("已删除走查账号：", LOGIN_NAME)
            return 0

        if account is None:
            account = accounts()
            fill_required(account, accounts, tenant_id=tenant_id, user_id=None)
            account.tenant_id = tenant_id
            account.login_name = LOGIN_NAME
            account.phone = PHONE
            session.add(account)
            session.flush()
            print("已创建账号：", account.id)
        else:
            print("账号已存在：", account.id)

        account.password_hash = hash_password(PASSWORD)
        if not account.phone:
            account.phone = PHONE
        # **必须显式激活**：auth.py 的登录判定要求
        #   user.status == "active"  且 user.must_set_password == False  且 member.status == "active"
        # 只靠列默认值会停在 pending，登录时提示"账号尚未激活"。
        account.status = "active"
        account.must_set_password = False

        for model in roles:
            existing = session.execute(select(model).where(model.user_id == account.id)).scalars().first()
            if existing is not None:
                existing.role = "teacher"
                continue
            row = model()
            fill_required(row, model, tenant_id=tenant_id, user_id=account.id)
            if "status" in {column.name for column in model.__table__.columns}:
                row.status = "active"
            session.add(row)
            print(f"已补角色行（{model.__tablename__}）：teacher")
        session.commit()

    print("\n已准备指定验收账号：", LOGIN_NAME, "（密码不输出）")
    print("走查结束后可执行：.venv\\Scripts\\python.exe tools\\create_walkthrough_teacher.py --delete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
