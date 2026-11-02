"""凭据解析链（T7.2 / §2.7 E1）。

```
能力请求 → ① 能力级覆盖 → ② 机构级 → ③ 平台级默认 → ④ 均无则明确报错
```

三个刻意的决定：

1. **覆盖层只记录"环境变量名"，磁盘上永远不出现密钥**。§2.7 对 BYOK 的前置条件是
   "密钥加密存储、连通性校验、用量计量与责任条款"三样齐备——把密钥写进 JSON 文件
   会立刻卡在第一样上。记环境变量名则完全绕开：运营方想给某个能力换一个 key，
   就在部署环境里放一个变量，然后在这里指过去。
2. **作用域只允许运营方级别**（capability / organization / platform）。
   `teacher:` / `actor:` 这类作用域在本平台**不存在**，写进去会明确报错并说明
   BYOK 的前置条件——这正是"**学生侧不依赖教师个人密钥**"这条硬约束的落地方式：
   链上根本没有一条路能读到某个教师的密钥。
3. **本次用了哪一级要能记录、且不带密钥**。`credential_record()` 只回
   `{level, source}`，可以直接写进任务视图与 evidence。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Iterable

from .core import AppError

# 运营方作用域：链上只会出现这三种。
OPERATOR_SCOPES = ("capability", "organization", "platform")
# 这些作用域在本平台不存在，出现即报错（BYOK 未开放）。
FORBIDDEN_SCOPES = ("teacher", "actor", "user", "personal")

BYOK_PRECONDITIONS = "密钥加密存储、连通性校验、用量计量与责任条款"


def credential_record(resolution: dict[str, Any] | None) -> dict[str, Any]:
    """写进任务视图 / evidence 的形状——**永不包含密钥**。"""
    if not resolution:
        return {"level": None, "source": None}
    return {"level": resolution.get("level"), "source": resolution.get("source")}


def load_store(settings) -> dict[str, Any]:
    """运营方维护的覆盖表：`{"capability:<id>": {"env": "VAR"}, "organization:<tenant>": {...}}`。"""
    path = getattr(settings, "credentials_path", None) if settings is not None else None
    if not path:
        return {}
    file = Path(str(path))
    if not file.is_file():
        return {}
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # 覆盖表坏掉时**不能**静默退回平台级：那会让"以为在用学校自己的 key"
        # 变成悄悄用了平台 key。宁可报错。
        raise AppError(503, "CREDENTIALS_UNREADABLE", "凭据覆盖表无法读取，请检查配置")
    if not isinstance(data, dict):
        raise AppError(503, "CREDENTIALS_UNREADABLE", "凭据覆盖表格式不正确")
    for scope in data:
        prefix = str(scope).split(":", 1)[0].strip().lower()
        if prefix in FORBIDDEN_SCOPES:
            raise AppError(403, "CREDENTIAL_SCOPE_FORBIDDEN",
                           "本平台不提供个人密钥作用域",
                           {"scope": scope, "preconditions": BYOK_PRECONDITIONS})
        if prefix not in OPERATOR_SCOPES:
            raise AppError(422, "CREDENTIAL_SCOPE_UNKNOWN", "未知的凭据作用域",
                           {"scope": scope, "allowed": list(OPERATOR_SCOPES)})
    return data


def resolve_credential(capability_id: str, *, settings=None, actor_role: str | None = None,
                       candidates: Iterable[tuple[str, str, str]] = (), required: bool = True) -> dict[str, Any] | None:
    """按 ①→②→③ 解析；`candidates` 是调用方已知的候选（level, source, key），按优先级给。

    返回 `{"capability_id", "level", "source", "api_key"}`；密钥只在这一处返回给调用方，
    不落盘、不进日志、不进 evidence。`required=False` 且都没有时返回 None。
    """
    store = load_store(settings)
    tenant = None
    if settings is not None:
        tenant = (getattr(settings, "tenant_id", None) or "").strip() or None

    scopes: list[tuple[str, str]] = [(f"capability:{capability_id}", "capability")]
    if tenant:
        scopes.append((f"organization:{tenant}", "organization"))
    # organization:* 也要能命中（单租户部署下 tenant_id 可能为空）
    scopes.extend((scope, "organization") for scope in store
                  if scope.startswith("organization:") and (scope, "organization") not in scopes)

    for scope, level in scopes:
        env_name = str((store.get(scope) or {}).get("env") or "").strip()
        if not env_name:
            continue
        value = (os.getenv(env_name) or "").strip()
        if value:
            return _finish(capability_id, level, f"env:{env_name}", value, actor_role)

    for level, source, key in candidates:
        if str(key or "").strip():
            return _finish(capability_id, level, source, str(key).strip(), actor_role)

    if required:
        raise AppError(503, "CREDENTIAL_MISSING", "该能力没有可用凭据，请检查服务器配置",
                       {"capability_id": capability_id, "chain": list(OPERATOR_SCOPES)})
    return None


def _finish(capability_id: str, level: str, source: str, key: str, actor_role: str | None) -> dict[str, Any]:
    if level not in OPERATOR_SCOPES:
        # 链上不可能出现教师作用域；真出现就是代码写错了，直接拦下来。
        raise AppError(403, "CREDENTIAL_SCOPE_FORBIDDEN", "本平台不提供个人密钥作用域",
                       {"capability_id": capability_id, "level": level,
                        "preconditions": BYOK_PRECONDITIONS})
    return {"capability_id": capability_id, "level": level, "source": source, "api_key": key}


def describe(capability_id: str, *, settings=None, actor_role: str | None = None) -> dict[str, Any]:
    """只读描述：这一级现在会用什么（不含密钥）。供状态接口使用。"""
    store = load_store(settings)
    tenant = (getattr(settings, "tenant_id", None) or "").strip() if settings is not None else ""
    overrides = [scope for scope in (f"capability:{capability_id}", f"organization:{tenant}")
                 if scope in store]
    return {"capability_id": capability_id, "overrides": overrides,
            "allowed_scopes": list(OPERATOR_SCOPES), "actor_role": actor_role}
