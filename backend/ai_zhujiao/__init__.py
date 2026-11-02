"""津课 AI 助教。

全部能力集中在本包内：课件边界、OpenAI 兼容大模型、多家 TTS 与路由。
主程序调用 ``attach(app)`` 挂载唯一的 AI 助教接口。
"""
from .luyou import attach

__all__ = ['attach']
