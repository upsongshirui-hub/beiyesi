import base64
import hashlib
import hmac
import secrets
import re


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    value = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**15, r=8, p=1, dklen=32, maxmem=128*1024*1024)
    return "scrypt$32768$8$1$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(value).decode()


def verify_password(password: str, encoded: str | None) -> bool:
    if not encoded or len(password) > 256:
        return False
    try:
        kind, n, r, p, salt, expected = encoded.split("$")
        if (kind, n, r, p) != ("scrypt", "32768", "8", "1"):
            return False
        actual = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32, maxmem=128*1024*1024)
        return hmac.compare_digest(actual, base64.b64decode(expected))
    except (ValueError, TypeError):
        return False


def random_token() -> str:
    return secrets.token_urlsafe(32)


def csrf_for_session(session_token: str) -> str:
    # Browser JS cannot read the HttpOnly session cookie. It receives this derived
    # token only through an authenticated same-origin JSON response.
    return digest("jinke-csrf-v1:" + session_token)


def password_validation_error(password: str) -> str | None:
    """Explain the shared password rule without ever echoing a password."""
    length = len(password)
    if length < 8:
        return f"密码长度不足：当前 {length} 位，至少需要 8 位。"
    if length > 128:
        return f"密码过长：当前 {length} 位，最多允许 128 位。"
    if not re.search(r"[A-Za-z]", password):
        return "密码需要至少包含一个英文字母（A–Z 或 a–z）。"
    if not re.search(r"[0-9]", password):
        return "密码需要至少包含一个数字（0–9）。"
    return None


def valid_password(password: str) -> bool:
    return password_validation_error(password) is None
