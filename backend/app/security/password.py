"""密码哈希：PBKDF2-SHA256（标准库，加盐 + 高迭代，避免 bcrypt 的 C 扩展编译依赖）。"""
import hashlib
import secrets

_ITERATIONS = 100_000
_ALGORITHM = "sha256"


def hash_password(password: str) -> str:
    """返回 'pbkdf2_sha256$<iterations>$<salt_hex>$<hash_hex>' 格式的哈希串。"""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac(
        _ALGORITHM, password.encode("utf-8"), salt, _ITERATIONS
    )
    return f"pbkdf2_{_ALGORITHM}${_ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_hex, hash_hex = stored.split("$")
        if not algo.startswith("pbkdf2"):
            return False
        dk = hashlib.pbkdf2_hmac(
            algo.removeprefix("pbkdf2_"),
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations),
        )
        return secrets.compare_digest(dk.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False
