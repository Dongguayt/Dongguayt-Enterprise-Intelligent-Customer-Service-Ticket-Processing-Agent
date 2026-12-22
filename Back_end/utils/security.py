from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

from config.auth_config import (
    JWT_SECRET_KEY,
    JWT_ALGORITHM,
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES,
)


# =================================
# 1. 密码哈希
# =================================

password_hash = PasswordHash.recommended()


def get_password_hash(password: str) -> str:
    """
    将明文密码转换为哈希值
    """
    return password_hash.hash(password)


# =================================
# 2. 密码验证
# =================================

def verify_password(
    plain_password: str,
    hashed_password: str
) -> bool:
    """
    验证用户输入的密码是否正确
    """
    return password_hash.verify(
        plain_password,
        hashed_password
    )


# =================================
# 3. JWT Token 生成
# =================================

def create_access_token(
    user_id: int,
    workspace_id: int
) -> str:
    """
    创建 JWT Access Token
    """

    expire = datetime.now(timezone.utc) + timedelta(
        minutes=JWT_ACCESS_TOKEN_EXPIRE_MINUTES
    )

    payload = {
        "sub": str(user_id),
        "workspace_id": workspace_id,
        "iat": datetime.now(timezone.utc),
        "exp": expire,
    }

    token = jwt.encode(
        payload,
        JWT_SECRET_KEY,
        algorithm=JWT_ALGORITHM
    )

    return token


# =================================
# 4. JWT Token 解码与验证
# =================================

def decode_access_token(token: str) -> dict:
    """
    验证 JWT 签名和有效期，并返回 Payload
    """

    payload = jwt.decode(
        token,
        JWT_SECRET_KEY,
        algorithms=[JWT_ALGORITHM],
        options={
            "require": ["sub", "workspace_id", "iat", "exp"]
        }
    )

    return payload