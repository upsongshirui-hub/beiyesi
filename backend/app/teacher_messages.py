# -*- coding: utf-8 -*-
"""把技术错误码翻译成教师能执行的话：卡在哪、下一步点哪里。

原则（用户定调）：平台先自己修，修不了才让教师看到；看到时必须是"人话 + 可执行动作"，
而不是 `PIPELINE_VALIDATION_FAILED` 这种内部代号。
"""
from __future__ import annotations

# 错误码 → (发生了什么, 下一步)
TEACHER_HINTS: dict[str, tuple[str, str]] = {
    "PIPELINE_VALIDATION_FAILED": ("课件内容没通过平台的质量校验，已自动尝试修复但仍不完整。",
                                   "点“重试本批”即可；同一份教材重试会复用已通过的部分，不重复扣费。"),
    "PIPELINE_REVIEW_FAILED": ("自动修订两轮后仍有审核问题，平台已保存可编辑草稿。",
                               "直接打开草稿预览，按提示点“继续优化”即可，不需要你逐条改写。"),
    "DSH_RESULT_MISSING": ("模型通道这次没有返回可用结果（通道抖动）。",
                           "点“重试”；平台会自动重试一次，超时或失败不会重复计费。"),
    "MODEL_TIMEOUT": ("模型响应超时（内容较多）。", "点“重试”；若连续失败，可先只选本章的一部分章节再生成。"),
    "MODEL_PROVIDER_ERROR": ("模型服务暂时不可用。", "等 1–2 分钟点“重试”；平台会换通道重试。"),
    "MODEL_RESPONSE_FAILED": ("模型返回的内容不完整。", "点“重试”；平台会重新生成这一批。"),
    "QMD_RESPONSE_INVALID": ("教材正文转换结果结构不完整。", "点“重试”；仍失败可尝试重新上传或换一份清晰版教材。"),
    "GENERATION_FAILED": ("生成过程意外中断。", "点“重试”；已完成的阶段会被复用。"),
    "GENERATION_STALLED": ("生成长时间没有进展，已被平台回收。", "点“重试”；平台会从最近的检查点继续。"),
    "WORKER_RESTARTED": ("平台服务重启，任务被中断。", "点“重试”；已完成的阶段会被复用。"),
    "GENERATION_CANCELLED": ("任务已取消。", "需要时重新点“生成课件”即可。"),
    "GENERATION_EARLY_FAILED": ("任务在启动阶段就失败了。", "检查教材是否已确认目录，然后重试。"),
    "RESOURCE_VALIDATION_FAILED": ("部分保留资源未通过校验。", "点“重试”；平台会重新生成这些资源。"),
    "INTERACTION_RULES_UNAVAILABLE": ("平台配置缺少交互规则文件，属于部署问题。", "联系管理员重启平台；这不是你的操作问题。"),
    "DIRECTORY_CONFIRMATION_REQUIRED": ("还没有确认教材目录。", "先完成目录确认，再点“生成课件”。"),
}


def failure_hint(error_code: str | None) -> dict[str, str] | None:
    """返回教师可读的失败说明；未知错误码给出通用兜底，绝不返回内部代号作为唯一信息。"""
    if not error_code:
        return None
    what, action = TEACHER_HINTS.get(
        error_code,
        ("这一步没有成功完成。", "点“重试”；若重复出现，把任务编号发给管理员，后台日志能定位到具体阶段。"))
    return {"error_code": error_code, "what_happened": what, "next_step": action}
