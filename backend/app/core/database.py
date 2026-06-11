"""
数据库连接与会话管理模块

使用 SQLAlchemy 2.0 异步引擎 + aiosqlite 驱动连接 SQLite 数据库。
采用单例模式管理数据库引擎和会话工厂。
"""

import os
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    """
    SQLAlchemy 声明式基类

    所有数据库模型都应继承此基类。
    使用 mapped_column() 声明字段（SQLAlchemy 2.0 风格）。
    """
    pass


# ---- 全局数据库引擎和会话工厂 ----
# 在应用生命周期内只创建一次，避免连接泄漏
_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


async def init_db() -> None:
    """
    初始化数据库连接

    - 创建异步引擎
    - 创建会话工厂
    - 确保数据目录存在
    - 创建所有数据表（如果不存在）
    """
    global _engine, _session_factory

    # 确保 SQLite 数据文件所在目录存在
    db_path = settings.DATABASE_URL.replace("sqlite+aiosqlite:///", "")
    db_dir = os.path.dirname(db_path)
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)

    # 创建异步引擎
    _engine = create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,       # 开发模式下打印 SQL 语句
        future=True,               # 启用 SQLAlchemy 2.0 风格
        pool_pre_ping=True,        # 连接前检测可用性
    )

    # 创建异步会话工厂
    _session_factory = async_sessionmaker(
        bind=_engine,
        class_=AsyncSession,
        expire_on_commit=False,    # 提交后不自动过期对象属性
    )

    # 自动创建所有数据表
    async with _engine.begin() as conn:
        # 导入所有模型，确保它们被注册到 Base.metadata
        from app.models.database import (
            Strategy,
            StrategyVersion,
            BacktestResult,
            Order,
            Position,
            Account,
            TradeHistory,
            CustomIndicator,
        )
        await conn.run_sync(Base.metadata.create_all)

        # 自动迁移: 检查并添加新列（SQLite 不支持 ALTER TABLE ADD COLUMN IF NOT EXISTS）
        await _auto_migrate(conn)

    print("[数据库] 初始化完成，SQLite 数据库就绪")


async def _auto_migrate(conn) -> None:
    """
    自动迁移: 检查并添加新列

    SQLite 的 CREATE TABLE IF NOT EXISTS 不会自动添加新列，
    需要手动检查列是否存在并执行 ALTER TABLE ADD COLUMN。

    Args:
        conn: 数据库连接对象
    """
    from sqlalchemy import text

    # 需要检查的列: (表名, 列名, 列定义)
    migrations = [
        ("backtest_results", "trades", "JSON"),
        ("strategies", "strategy_category", "VARCHAR(20) DEFAULT 'trading'"),
    ]

    for table, column, col_type in migrations:
        try:
            # 查询表的列信息
            result = await conn.execute(text(f"PRAGMA table_info({table})"))
            columns = [row[1] for row in result.fetchall()]
            if column not in columns:
                await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}"))
                print(f"[数据库迁移] 已添加列: {table}.{column}")
        except Exception as e:
            print(f"[数据库迁移] 检查列 {table}.{column} 时出错: {e}")


async def close_db() -> None:
    """
    关闭数据库连接

    在应用关闭时释放所有数据库资源。
    """
    global _engine, _session_factory

    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None
        print("[数据库] 连接已关闭")


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """
    获取数据库会话（依赖注入用法）

    用于 FastAPI 的 Depends 注入:
        @app.get("/items")
        async def get_items(session: AsyncSession = Depends(get_session)):
            ...

    Yields:
        AsyncSession: 异步数据库会话

    Raises:
        RuntimeError: 如果数据库未初始化
    """
    if _session_factory is None:
        raise RuntimeError("数据库未初始化，请先调用 init_db()")

    async with _session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


def get_engine() -> AsyncEngine:
    """
    获取数据库引擎实例

    Returns:
        AsyncEngine: 异步数据库引擎

    Raises:
        RuntimeError: 如果数据库未初始化
    """
    if _engine is None:
        raise RuntimeError("数据库未初始化，请先调用 init_db()")
    return _engine
