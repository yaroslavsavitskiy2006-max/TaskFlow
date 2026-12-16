"""Static configuration is read from the process environment at startup."""

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    dsn: str = field(repr=False)
    secret: str = field(repr=False)
    origins: tuple[str, ...] = ()
    max_body: int = 1048576
    pool_size: int = 12

    @classmethod
    def load(cls):
        origins = tuple(s.strip() for s in os.getenv("CORS_ORIGINS", "").split(",") if s.strip())
        settings = cls(
            os.getenv("DATABASE_URL", ""),
            os.environ["JWT_SECRET"],
            origins,
            int(os.getenv("MAX_BODY_BYTES", "1048576")),
            int(os.getenv("POOL_SIZE", "12")),
        )
        if len(settings.secret.encode()) < 32 or min(settings.max_body, settings.pool_size) < 1:
            raise ValueError("Check JWT_SECRET (>= 32 bytes), MAX_BODY_BYTES and POOL_SIZE")
        if "*" in origins:
            raise ValueError("CORS_ORIGINS must name individual origins")
        return settings
