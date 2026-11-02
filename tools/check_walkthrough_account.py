"""只读核对显式指定的合成验收账号，不提供默认账号或密码。"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.getenv("JINKE_WALKTHROUGH_DATABASE_URL"))
    parser.add_argument("--login-name", default=os.getenv("JINKE_WALKTHROUGH_LOGIN"))
    args = parser.parse_args()
    password = os.getenv("JINKE_WALKTHROUGH_PASSWORD", "")
    if not args.database_url or not args.login_name or not password:
        parser.error("须指定 JINKE_WALKTHROUGH_DATABASE_URL、LOGIN、PASSWORD；不读取默认数据库。")

    from app.config import Settings
    from app.security import verify_password
    from app import models
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    settings = Settings()
    engine = create_engine(args.database_url)
    with Session(engine) as session:
        account = session.execute(select(models.UserAccount).where(
            models.UserAccount.tenant_id == settings.tenant_id,
            models.UserAccount.login_name == args.login_name)).scalar_one_or_none()
        if account is None:
            print("没有找到指定验收账号")
            return 1
        print("account.id =", account.id)
        print("login_name =", account.login_name)
        print("status =", account.status)
        print("must_set_password =", account.must_set_password)
        matched = verify_password(password, account.password_hash)
        print("supplied_password_matches =", matched)
        members = session.execute(select(models.TenantMember).where(
            models.TenantMember.user_id == account.id)).scalars().all()
        for member in members:
            print("member:", member.id, "| role =", member.role, "| status =", member.status,
                  "| tenant =", member.tenant_id)
    return 0 if matched else 1


if __name__ == "__main__":
    raise SystemExit(main())
