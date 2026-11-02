# -*- coding: utf-8 -*-
"""技能包 API：模型/教师可在平台内读取技能、提交升级提案，管理员审批升版与回滚。"""
from __future__ import annotations

from typing import Literal

from fastapi import Request

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StrictStr

from . import skill_registry
from .core import require_roles

router = APIRouter()


class SkillEdit(BaseModel):
    section_id: StrictStr = Field(min_length=1, max_length=300)
    content: StrictStr = Field(min_length=1, max_length=100_000)


class SkillProposalCreate(BaseModel):
    title: StrictStr = Field(min_length=1, max_length=120)
    rationale: StrictStr = Field(default="", max_length=2000)
    edits: list[SkillEdit] = Field(min_length=1, max_length=10)


class SkillRollbackRequest(BaseModel):
    version: StrictStr = Field(min_length=1, max_length=40)


@router.get("/authoring-skills")
def list_authoring_skills(actor=Depends(require_roles("teacher", "admin"))):
    """列出平台可用技能包（平台设计层 + DSH 适配层），含版本与摘要。"""
    return {"items": skill_registry.list_skills()}


@router.get("/authoring-skills/{name}")
def get_authoring_skill(name: str, actor=Depends(require_roles("teacher", "admin"))):
    """技能概况：版本、摘要、章节清单、变更记录。"""
    return skill_registry.get_skill(name)


@router.get("/authoring-skills/{name}/sections/{section_id:path}")
def read_authoring_skill_section(name: str, section_id: str,
                                 actor=Depends(require_roles("teacher", "admin"))):
    """读取技能的一节原文（模型/教师按需取用，而不是一次性塞满提示词）。"""
    return {"name": name, "section_id": section_id,
            "content": skill_registry.read_section(name, section_id)}


@router.get("/authoring-skills/{name}/proposals")
def list_skill_proposals(name: str, actor=Depends(require_roles("teacher", "admin"))):
    return {"items": skill_registry.list_proposals(name)}


@router.post("/authoring-skills/{name}/proposals")
def create_skill_proposal(name: str, body: SkillProposalCreate,
                          actor=Depends(require_roles("teacher", "admin"))):
    """教师/教研提交技能改进提案（只落提案，不直接改生效技能）。"""
    proposal = skill_registry.create_proposal(
        actor, name, title=body.title, rationale=body.rationale,
        edits=[edit.model_dump() for edit in body.edits])
    return {"proposal": proposal}


@router.post("/authoring-skills/{name}/proposals/{proposal_id}/approve")
def approve_skill_proposal(name: str, proposal_id: str,
                           actor=Depends(require_roles("admin"))):
    """管理员审批：升 minor 版本、写 CHANGELOG、留快照；下一次生成即用新版本。"""
    return skill_registry.approve_proposal(actor, name, proposal_id)


@router.get("/authoring-skills/{name}/versions")
def list_skill_versions(name: str, actor=Depends(require_roles("admin"))):
    return {"items": skill_registry.versions(name)}


@router.post("/authoring-skills/{name}/rollback")
def rollback_skill(name: str, body: SkillRollbackRequest,
                   actor=Depends(require_roles("admin"))):
    """回滚到某个快照版本（回滚前会先给当前版本留快照）。"""
    return skill_registry.rollback(actor, name, body.version)

@router.get("/authoring-cases")
def search_authoring_cases(template: str | None = None, q: str = "", limit: int = 5,
                           request: Request = None,
                           actor=Depends(require_roles("teacher", "admin"))):
    """检索通过验收的课件片段（按模板/关键词），供制作前参考。"""
    from .authoring_cases import search_cases
    store = getattr(request.app.state, "qmd_store", None)
    if store is None:
        return {"items": [], "note": "课件存储尚未就绪"}
    return {"items": search_cases(store.storage_dir, owner_id=actor.id, tenant_id=actor.tenant_id,
                                  template=template, query=q, limit=limit)}
