"""Phone normalization and the SMS adapter boundary.

Set REGISTRATION_MODE=self_service and SMS_MODE=development explicitly for local
evaluation. A real deployment must set SMS_MODE=provider and install a callable on
app.state.registration_sms_sender(phone, code, expires_in). The adapter must
raise on failed delivery and configure its own bounded network timeout. No
provider credentials or example success response are supplied by this module.
"""
import ipaddress
import re

from .core import AppError


def normalize_phone(value: str) -> str:
    value = value.strip()
    if value.startswith("+86"):
        value = value[3:].strip()
    if not re.fullmatch(r"1[3-9][0-9]{9}", value):
        raise AppError(422, "INVALID_PHONE", "请输入有效的 11 位中国大陆手机号")
    return value


def is_loopback_request(request) -> bool:
    # Forwarded headers are deliberately ignored. Configure the ASGI server to
    # ignore proxy headers as well when using development mode.
    try:
        address = ipaddress.ip_address(request.client.host if request.client else "")
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        return address.is_loopback
    except ValueError:
        return False


def registration_config(request):
    mode = request.app.state.settings.sms_mode
    self_service = request.app.state.settings.registration_mode == "self_service"
    development = self_service and mode == "development" and is_loopback_request(request)
    provider = self_service and mode == "provider" and callable(getattr(request.app.state, "registration_sms_sender", None))
    return {"enabled": development or provider,
            "sms_mode": mode if mode in {"development", "provider"} else "disabled",
            "development_codes": development}


def require_registration(request):
    # Both POST endpoints call this before accessing accounts or challenges.
    # Unknown configuration values fail closed just like the default invite mode.
    if request.app.state.settings.registration_mode != "self_service":
        raise AppError(403, "REGISTRATION_INVITE_ONLY", "平台采用邀请制，请联系管理员开通账号")
    config = registration_config(request)
    if not config["enabled"]:
        if config["sms_mode"] == "development":
            raise AppError(403, "REGISTRATION_LOCAL_ONLY", "当前是本机验证码测试模式，请在服务器本机打开页面；在线注册需先配置短信服务")
        raise AppError(503, "SMS_NOT_CONFIGURED", "暂未开通短信注册，请联系平台负责人配置短信服务")
    return config


def send_registration_code(request, phone, code):
    config = require_registration(request)
    if config["development_codes"]:
        return
    try:
        request.app.state.registration_sms_sender(
            phone, code, request.app.state.settings.registration_code_seconds)
    except Exception as error:
        raise AppError(502, "SMS_DELIVERY_FAILED", "验证码发送失败，请稍后重试") from error
