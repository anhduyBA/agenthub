"""Hash mật khẩu bằng Argon2id.

Giữ tham số mặc định của argon2-cffi (t=3, 64 MiB, p=4), một cấu hình RFC 9106
khuyến nghị. Hash đã gồm muối và tham số, nên đổi tham số sau này vẫn đọc được hash cũ.
"""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Sai mật khẩu hoặc hash hỏng đều trả False, không ném lỗi ra ngoài."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False
