"""Run from backend: python -m app.cli init-admin (interactive credentials only)."""
import argparse
from getpass import getpass

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from .config import Settings
from .core import AppError, normalize_login_name
from .models import AuditLog, Tenant, TenantMember, UserAccount
from .security import hash_password, password_validation_error


def prompt_password():
    print("密码规则：8–128 位，至少包含一个英文字母和一个数字。")
    print("输入密码时不会显示字符或星号，这是正常现象；输入完成后按回车。")
    print("输入有误可当场重试；按 Ctrl+C 可取消初始化。")
    while True:
        password = getpass("设置密码：")
        error = password_validation_error(password)
        if error:
            print(error + " 请重新输入。")
            continue
        if password != getpass("再次输入密码："):
            print("两次输入的密码不一致，请重新设置并确认密码。")
            continue
        return password


def init_tenant():
    """Create the single-school namespace without requiring an administrator."""
    settings = Settings()
    engine = create_engine(settings.database_url)
    with Session(engine) as db:
        if not db.get(Tenant, settings.tenant_id):
            db.add(Tenant(id=settings.tenant_id, name=settings.tenant_name))
            db.commit()
        if settings.registration_mode == "self_service":
            print("教学平台已就绪；配置可用短信服务后，教师与学生可在登录页自行注册。")
        else:
            print("教学平台已就绪，当前采用邀请制；请初始化管理员并由管理员开通教师与学生账号。")


def init_admin():
    settings = Settings()
    engine = create_engine(settings.database_url)
    with Session(engine) as db:
        if db.scalar(select(TenantMember).where(TenantMember.tenant_id == settings.tenant_id, TenantMember.role == "admin")):
            print("管理员已存在；没有修改账号或凭据。")
            return
        print("首次启动：创建平台管理员。账号和姓名填写后，密码输错可直接重试。")
        while True:
            try:
                login_name = normalize_login_name(input("管理员登录账号（2–64 位英文字母、数字或 _.@-）："))
            except AppError as exc:
                print(exc.message + "，请重新输入。")
                continue
            if db.scalar(select(UserAccount).where(UserAccount.tenant_id == settings.tenant_id, UserAccount.login_name == login_name)):
                print("该账号已被使用，请选择另一个管理员登录账号。")
                continue
            break
        while True:
            display_name = input("管理员姓名：").strip()
            if 1 <= len(display_name) <= 120:
                break
            print("姓名长度应为 1–120 位，请重新输入。")
        password = prompt_password()
        tenant = db.get(Tenant, settings.tenant_id)
        if not tenant:
            tenant = Tenant(id=settings.tenant_id, name=settings.tenant_name)
            db.add(tenant)
            db.flush()
        else:
            db.scalar(select(Tenant).where(Tenant.id == settings.tenant_id).with_for_update())
        if db.scalar(select(TenantMember).where(TenantMember.tenant_id == settings.tenant_id, TenantMember.role == "admin")):
            raise SystemExit("管理员已由另一次初始化创建。")
        if db.scalar(select(UserAccount).where(UserAccount.tenant_id == settings.tenant_id, UserAccount.login_name == login_name)):
            raise SystemExit("账号已存在，不能覆盖。")
        user = UserAccount(tenant_id=settings.tenant_id, login_name=login_name, password_hash=hash_password(password), status="active", must_set_password=False)
        db.add(user)
        db.flush()
        member = TenantMember(tenant_id=settings.tenant_id, user_id=user.id, role="admin", display_name=display_name, provisioning_source="cli_initialized")
        db.add(member)
        db.flush()
        db.add(AuditLog(tenant_id=settings.tenant_id, actor_member_id=member.id, action="admin.initialized", target_type="tenant_member", target_id=member.id))
        db.commit()
        print("管理员创建成功。请访问 /admin/login，使用刚设置的账号和密码登录。")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["init-admin", "init-tenant"])
    args = parser.parse_args()
    if args.command == "init-tenant":
        init_tenant()
    elif args.command == "init-admin":
        try:
            init_admin()
        except (EOFError, KeyboardInterrupt):
            print("\n已取消管理员初始化。尚未完成的账号不会保存；下次启动可重新设置。")
            raise SystemExit(130) from None


if __name__ == "__main__":
    main()
