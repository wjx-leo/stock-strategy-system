"""
应用核心配置模块

使用 pydantic-settings 从环境变量和 .env 文件加载配置。
所有敏感信息通过环境变量注入，不得硬编码。
"""

import os
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    应用配置类

    配置优先级: 环境变量 > .env 文件 > 类属性默认值
    """

    # ---- 基础信息 ----
    PROJECT_NAME: str = "股票策略验证系统"
    VERSION: str = "0.1.0"
    DESCRIPTION: str = "股票策略验证、回测与模拟交易系统"

    # ---- 运行环境 ----
    ENVIRONMENT: str = "development"  # development | staging | production
    DEBUG: bool = True

    # ---- 服务配置 ----
    HOST: str = "0.0.0.0"
    PORT: int = 8010

    # ---- 数据库配置 (SQLite) ----
    # SQLite 数据库文件路径，相对于 backend 目录
    DATABASE_URL: str = "sqlite+aiosqlite:///./data/stock_strategy.db"

    # ---- CORS 配置 ----
    # 允许的前端域名列表
    CORS_ORIGINS: List[str] = [
        "http://localhost:3000",   # Next.js 开发服务器
        "http://127.0.0.1:3000",
        "http://localhost:3001",   # 备用端口
    ]

    # ---- JWT 认证配置 ----
    SECRET_KEY: str = "your-secret-key-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 令牌有效期：24 小时

    # ---- 行情数据源配置 ----
    # mootdx 行情服务器地址
    MOOTDX_SERVER_IP: str = "119.147.212.81"
    MOOTDX_SERVER_PORT: int = 7709

    # ---- 日志配置 ----
    LOG_LEVEL: str = "INFO"
    LOG_FILE: str = "logs/app.log"

    # ---- 数据缓存配置 ----
    DATA_CACHE_DIR: str = "data/cache"
    CACHE_EXPIRE_HOURS: int = 24

    model_config = SettingsConfigDict(
        env_file=".env",              # 从 .env 文件加载
        env_file_encoding="utf-8",
        case_sensitive=True,          # 配置项名称大小写敏感
        extra="ignore",               # 忽略未声明的环境变量
    )


# 全局配置单例
settings = Settings()


def get_settings() -> Settings:
    """
    获取配置实例

    供 FastAPI 依赖注入使用:
        @app.get("/config")
        async def get_config(cfg: Settings = Depends(get_settings)):
            return cfg
    """
    return settings
