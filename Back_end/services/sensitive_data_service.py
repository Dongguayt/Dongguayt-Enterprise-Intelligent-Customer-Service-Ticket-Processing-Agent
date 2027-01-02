import re


class SensitiveDataService:
    """检测明显的敏感凭证格式。"""

    SECRET_PATTERN = re.compile(

        # Bearer Token
        r"\bbearer\s+[a-z0-9._~+/=-]{8,}"

        # 常见 API Key
        r"|\bsk-[a-z0-9_-]{16,}"

        # 显式键值形式的凭证
        r"|(?:api[_ -]?key|(?:access[_ -]?)?token|密码|密钥|令牌)"
        r"""["']?\s*[:=：]\s*["']?[^\s"'，。；,;]{6,}"""

        # 常见 JWT 格式
        r"|\beyJ[\w-]+\.[\w-]+\.[\w-]+",

        re.IGNORECASE,
    )

    @classmethod
    def contains_secret(
        cls,
        text: str,
    ) -> bool:

        if not text:
            return False

        return bool(
            cls.SECRET_PATTERN.search(text)
        )

    @classmethod
    def redact(
        cls,
        text: str,
    ) -> str:

        if not text:
            return text

        return cls.SECRET_PATTERN.sub(
            "[REDACTED]",
            text,
        )