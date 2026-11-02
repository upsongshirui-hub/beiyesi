"""Interactive administrator setup regressions using synthetic credentials only."""
import sys
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app import cli
from app.models import AuditLog, Base, Tenant, TenantMember, UserAccount
from app.security import hash_password, verify_password


VALID_PASSWORD = "Admin2026!"


@pytest.fixture
def isolated_database(tmp_path, monkeypatch):
    database_url = "sqlite:///" + (tmp_path / "cli-test.db").as_posix()
    tenant_id = str(uuid4())
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("TENANT_ID", tenant_id)
    monkeypatch.setenv("TENANT_NAME", "CLI 测试学校")
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)  # Test isolation only, never a production setup.
    yield engine, tenant_id
    engine.dispose()


def interactive_answers(monkeypatch, text_answers, password_answers):
    """Record prompts without printing or embedding submitted passwords in errors."""
    text = iter(text_answers)
    passwords = iter(password_answers)
    prompts = {"input": [], "password": []}

    def read(prompt):
        prompts["input"].append(prompt)
        value = next(text)
        if isinstance(value, BaseException):
            raise value
        return value

    def read_password(prompt):
        prompts["password"].append(prompt)
        value = next(passwords)
        if isinstance(value, BaseException):
            raise value
        return value

    monkeypatch.setattr("builtins.input", read)
    monkeypatch.setattr(cli, "getpass", read_password)
    return prompts


def assert_created_once(engine, tenant_id, *, login="admin", name="测试管理员", password=VALID_PASSWORD):
    with Session(engine) as db:
        users = list(db.scalars(select(UserAccount)))
        members = list(db.scalars(select(TenantMember)))
        assert len(users) == len(members) == 1
        user, member = users[0], members[0]
        assert user.tenant_id == tenant_id
        assert user.login_name == login
        assert user.status == "active"
        assert not user.must_set_password
        assert user.password_hash != password
        assert user.password_hash.startswith("scrypt$")
        assert verify_password(password, user.password_hash)
        assert member.role == "admin"
        assert member.user_id == user.id
        assert member.display_name == name
        assert db.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.action == "admin.initialized")) == 1
        return user.id, user.password_hash


def assert_no_password_echo(captured, *passwords):
    output = captured.out + captured.err
    for password in passwords:
        assert password not in output
    assert "Traceback" not in output


def test_init_tenant_is_noninteractive_and_preserves_existing_school_and_credentials(
    isolated_database, monkeypatch, capsys,
):
    engine, tenant_id = isolated_database

    def unexpected_prompt(_):
        pytest.fail("School initialization must not request an account or password.")

    monkeypatch.setattr("builtins.input", unexpected_prompt)
    monkeypatch.setattr(cli, "getpass", unexpected_prompt)
    monkeypatch.setattr(sys, "argv", ["app.cli", "init-tenant"])
    cli.main()
    with Session(engine) as db:
        tenant = db.get(Tenant, tenant_id)
        assert tenant.name == "CLI 测试学校" and tenant.status == "active"
        original_created_at = tenant.created_at
        for model in (UserAccount, TenantMember, AuditLog):
            assert db.scalar(select(func.count()).select_from(model)) == 0
        # A later startup must preserve operator changes and existing accounts,
        # including a deliberately disabled school, instead of reactivating it.
        tenant.name = "已配置学校名称"
        tenant.status = "disabled"
        password_hash = hash_password(VALID_PASSWORD)
        user = UserAccount(tenant_id=tenant_id, login_name="existing_teacher",
            password_hash=password_hash, status="active", must_set_password=False)
        db.add(user)
        db.flush()
        user_id = user.id
        member = TenantMember(tenant_id=tenant_id, user_id=user.id, role="teacher",
            display_name="已有教师", provisioning_source="phone_registration")
        db.add(member)
        db.flush()
        member_id = member.id
        db.commit()
    monkeypatch.setenv("TENANT_NAME", "新环境变量中的名称")
    cli.main()
    cli.main()
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Tenant)) == 1
        tenant = db.get(Tenant, tenant_id)
        assert (tenant.name, tenant.status, tenant.created_at) == (
            "已配置学校名称", "disabled", original_created_at)
        assert db.scalar(select(func.count()).select_from(UserAccount)) == 1
        assert db.scalar(select(func.count()).select_from(TenantMember)) == 1
        user = db.get(UserAccount, user_id)
        assert user.login_name == "existing_teacher"
        assert user.password_hash == password_hash
        assert user.status == "active" and not user.must_set_password
        member = db.get(TenantMember, member_id)
        assert member.user_id == user_id and member.role == "teacher"
        assert member.display_name == "已有教师"
        assert db.scalar(select(func.count()).select_from(AuditLog)) == 0
    assert_no_password_echo(capsys.readouterr(), VALID_PASSWORD)


def test_seven_character_password_explains_length_and_retries_in_place(
    isolated_database, monkeypatch, capsys,
):
    engine, tenant_id = isolated_database
    short_password = "a234567"
    prompts = interactive_answers(monkeypatch, ["admin", "测试管理员"],
                                  [short_password, VALID_PASSWORD, VALID_PASSWORD])
    cli.init_admin()
    captured = capsys.readouterr()
    assert "当前 7 位" in captured.out
    assert "至少" in captured.out and "8 位" in captured.out
    assert "管理员创建成功" in captured.out
    assert "不会显示字符或星号" in captured.out
    assert len(prompts["input"]) == 2  # The already accepted name/account stay intact.
    assert len(prompts["password"]) == 3  # Invalid input never asks for confirmation.
    assert_created_once(engine, tenant_id)
    assert_no_password_echo(captured, short_password, VALID_PASSWORD)


@pytest.mark.parametrize(("invalid_password", "reason"), [
    ("12345678", "密码需要至少包含一个英文字母"),
    ("OnlyLetters", "密码需要至少包含一个数字"),
    ("A1" + "x" * 127, "当前 129 位"),
])
def test_password_validation_reports_specific_reason_then_accepts_retry(
    isolated_database, monkeypatch, capsys, invalid_password, reason,
):
    engine, tenant_id = isolated_database
    prompts = interactive_answers(monkeypatch, ["admin", "测试管理员"],
                                  [invalid_password, VALID_PASSWORD, VALID_PASSWORD])
    cli.init_admin()
    captured = capsys.readouterr()
    assert reason in captured.out
    assert len(prompts["input"]) == 2
    assert len(prompts["password"]) == 3
    assert_created_once(engine, tenant_id)
    assert_no_password_echo(captured, invalid_password, VALID_PASSWORD)


def test_confirmation_mismatch_restarts_password_entry_without_losing_identity(
    isolated_database, monkeypatch, capsys,
):
    engine, tenant_id = isolated_database
    first_password = "Original2026!"
    incorrect_confirmation = "Different2026!"
    prompts = interactive_answers(monkeypatch, ["admin", "测试管理员"], [
        "a234567", "12345678", "OnlyLetters", first_password,
        incorrect_confirmation, VALID_PASSWORD, VALID_PASSWORD,
    ])
    cli.init_admin()
    captured = capsys.readouterr()
    assert "两次输入的密码不一致" in captured.out
    assert len(prompts["input"]) == 2
    assert len(prompts["password"]) == 7
    # A mismatch must return to the first password prompt, then ask confirmation again.
    assert prompts["password"][5] == prompts["password"][0]
    assert prompts["password"][6] == prompts["password"][4]
    _, encoded = assert_created_once(engine, tenant_id)
    assert not verify_password(first_password, encoded)
    assert_no_password_echo(captured, first_password, incorrect_confirmation, VALID_PASSWORD)


def test_invalid_username_and_name_retry_only_the_current_field(
    isolated_database, monkeypatch, capsys,
):
    engine, tenant_id = isolated_database
    prompts = interactive_answers(monkeypatch,
        ["a", "bad name", "ADMIN", "", " " * 3, "名" * 121, "测试管理员"],
        [VALID_PASSWORD, VALID_PASSWORD])
    cli.init_admin()
    captured = capsys.readouterr()
    assert "请重新输入" in captured.out
    assert "姓名长度" in captured.out
    assert len(prompts["input"]) == 7
    assert len(set(prompts["input"][:3])) == 1
    assert len(set(prompts["input"][3:])) == 1
    assert prompts["input"][0] != prompts["input"][3]
    assert_created_once(engine, tenant_id)
    assert_no_password_echo(captured, VALID_PASSWORD)


def test_existing_admin_skips_all_prompts_and_preserves_credentials(
    isolated_database, monkeypatch, capsys,
):
    engine, tenant_id = isolated_database
    interactive_answers(monkeypatch, ["admin", "测试管理员"],
                        [VALID_PASSWORD, VALID_PASSWORD])
    cli.init_admin()
    user_id, password_hash = assert_created_once(engine, tenant_id)
    capsys.readouterr()

    def unexpected_prompt(_):
        pytest.fail("An existing administrator must not be prompted for credentials.")

    monkeypatch.setattr("builtins.input", unexpected_prompt)
    monkeypatch.setattr(cli, "getpass", unexpected_prompt)
    cli.init_admin()
    captured = capsys.readouterr()
    assert "管理员已存在" in captured.out
    assert assert_created_once(engine, tenant_id) == (user_id, password_hash)
    assert_no_password_echo(captured, VALID_PASSWORD)


@pytest.mark.parametrize("interrupt", [EOFError, KeyboardInterrupt])
@pytest.mark.parametrize("stage", ["username", "name", "password", "confirmation"])
def test_main_cancellation_is_clean_and_never_creates_an_account(
    isolated_database, monkeypatch, capsys, interrupt, stage,
):
    engine, _ = isolated_database
    if stage == "username":
        text, passwords = [interrupt()], []
    elif stage == "name":
        text, passwords = ["admin", interrupt()], []
    elif stage == "password":
        text, passwords = ["admin", "测试管理员"], [interrupt()]
    else:
        text, passwords = ["admin", "测试管理员"], [VALID_PASSWORD, interrupt()]
    interactive_answers(monkeypatch, text, passwords)
    monkeypatch.setattr(sys, "argv", ["app.cli", "init-admin"])
    with pytest.raises(SystemExit) as exited:
        cli.main()
    assert exited.value.code == 130
    captured = capsys.readouterr()
    assert "已取消" in captured.out
    assert "不会保存" in captured.out or "未创建" in captured.out
    assert_no_password_echo(captured, VALID_PASSWORD)
    with Session(engine) as db:
        for model in (UserAccount, TenantMember, AuditLog, Tenant):
            assert db.scalar(select(func.count()).select_from(model)) == 0
