"""媒体层（T5.7 的前置，§2.9 补记把它从"对象存储"收窄为"独立媒体存储层"）。

**真正的约束不是"必须有云桶"，而是"二进制不进 JSON 目录 + 可流式取用"**：
讲解音频早就是这么做的（内容哈希文件 + 独立目录 + 同源 `FileResponse`），
这里把同一套做法抽出来给视频/图片用。对象存储按 §4.5 的 **C 档可替换** 后续接入——
接口保持"按 digest 取文件"，换成 S3 兼容实现时上层不用改。

三个刻意的决定：

1. **内容寻址**：文件名就是内容的 sha256（用 `key()` 算），所以同内容不会存两份，
   也不会因为重复生成而覆盖别人的文件。
2. **digest 与后缀都走白名单**：路径由 digest 拼出来，**绝不接受调用方给的路径**——
   这是防目录穿越的第一道，也是唯一一道需要的地方。
3. **按后缀定 media_type**：视频要能被浏览器 `<video>` 直接播，所以响应类型不能猜错；
   未知后缀直接拒绝，而不是发一个 `application/octet-stream` 让前端莫名其妙。
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from .core import AppError

# 允许落进媒体层的类型。刻意短：每多一种就多一份"浏览器能不能播"的责任。
MEDIA_TYPES = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".png": "image/png",
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def media_type_for(suffix: str) -> str:
    resolved = MEDIA_TYPES.get(suffix.lower())
    if not resolved:
        raise AppError(422, "MEDIA_TYPE_UNSUPPORTED", "不支持的媒体类型",
                       {"suffix": suffix, "allowed": sorted(MEDIA_TYPES)})
    return resolved


class MediaStore:
    """本地媒体目录：`<root>/<digest><suffix>` + 一份 `<digest>.json` 元数据。"""

    def __init__(self, directory: str | Path):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    # ---- 内容寻址 -------------------------------------------------------------
    @staticmethod
    def key(*parts: Any) -> str:
        payload = json.dumps([str(part) for part in parts], ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @staticmethod
    def digest_of(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def _valid(self, digest: str) -> bool:
        return len(digest) == 64 and all(char in "0123456789abcdef" for char in digest)

    def path(self, digest: str, suffix: str = ".mp4") -> Path:
        """按 digest 取文件。**digest 与后缀都必须合法**，否则 404（不泄漏目录结构）。"""
        if not self._valid(digest):
            raise AppError(404, "MEDIA_NOT_FOUND", "媒体不存在")
        if suffix.lower() not in MEDIA_TYPES:
            raise AppError(404, "MEDIA_NOT_FOUND", "媒体不存在")
        path = self.directory / f"{digest}{suffix.lower()}"
        if not path.is_file():
            raise AppError(404, "MEDIA_NOT_FOUND", "媒体不存在")
        return path

    def exists(self, digest: str, suffix: str = ".mp4") -> bool:
        try:
            self.path(digest, suffix)
        except AppError:
            return False
        return True

    # ---- 写入 -----------------------------------------------------------------
    def save(self, data: bytes, *, suffix: str, meta: dict[str, Any] | None = None) -> dict[str, Any]:
        """原子写入并返回引用信息。内容相同则复用已有文件（内容寻址的自然结果）。"""
        media_type = media_type_for(suffix)          # 不支持的扩展名在写之前就拒绝
        if not data:
            raise AppError(422, "MEDIA_EMPTY", "媒体内容为空")
        digest = self.digest_of(data)
        target = self.directory / f"{digest}{suffix.lower()}"
        if not target.is_file():
            temporary = target.with_suffix(target.suffix + ".part")
            temporary.write_bytes(data)
            os.replace(temporary, target)            # 原子替换：不会留下半截文件
        record = {"digest": digest, "suffix": suffix.lower(), "bytes": len(data),
                  "media_type": media_type, "reason": "created" if not (self.directory / f"{digest}.json").is_file() else "reused",
                  **(meta or {})}
        (self.directory / f"{digest}.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        record["reused"] = record.pop("reason") == "reused"
        return record

    def meta(self, digest: str) -> dict[str, Any] | None:
        if not self._valid(digest):
            return None
        try:
            return json.loads((self.directory / f"{digest}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def resolve(self, digest: str) -> tuple[Path, str]:
        """按 digest 找回文件与它的 media_type。

        后缀**从元数据里取**，所以外部地址可以只有 digest（`/media/<digest>`），
        前端不必知道是 mp4 还是 webm；而校验仍然只信任白名单。
        """
        meta = self.meta(digest)
        suffix = str((meta or {}).get("suffix") or "")
        if not suffix:
            raise AppError(404, "MEDIA_NOT_FOUND", "媒体不存在")
        path = self.path(digest, suffix)
        return path, media_type_for(suffix)

    def url(self, digest: str, source_id: str) -> str:
        """同源流式地址。与讲解音频同形，前端/学生端不需要知道文件在哪。"""
        return f"/api/v1/source-documents/{source_id}/media/{digest}"

    def status(self) -> dict[str, Any]:
        files = [item for item in self.directory.glob("*") if item.suffix.lower() in MEDIA_TYPES]
        return {"directory": str(self.directory), "files": len(files),
                "bytes": sum(item.stat().st_size for item in files),
                "types": sorted(MEDIA_TYPES)}
