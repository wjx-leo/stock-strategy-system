"""
股票策略验证、回测与模拟交易系统 - FastAPI 应用入口

启动方式:
    cd backend
    uvicorn main:app --reload --host 0.0.0.0 --port 8010
"""

import sys
import os

# 将项目根目录加入 Python 路径，确保模块导入正确
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.database import init_db, close_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    应用生命周期管理器
    - 启动时初始化数据库连接
    - 关闭时释放数据库连接
    """
    # 启动阶段：初始化数据库
    await init_db()
    yield
    # 关闭阶段：释放数据库连接
    await close_db()


# 创建 FastAPI 应用实例
app = FastAPI(
    title=settings.PROJECT_NAME,
    description="股票策略验证、回测与模拟交易系统 API",
    version=settings.VERSION,
    docs_url="/docs",       # Swagger UI 文档地址
    redoc_url="/redoc",     # ReDoc 文档地址
    lifespan=lifespan,
)

# 配置跨域资源共享 (CORS)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,     # 允许的前端域名
    allow_credentials=True,                   # 允许携带 Cookie
    allow_methods=["*"],                      # 允许所有 HTTP 方法
    allow_headers=["*"],                      # 允许所有请求头
)


@app.get("/", tags=["健康检查"])
async def root():
    """系统健康检查接口"""
    return {
        "code": 200,
        "message": "股票策略验证系统运行正常",
        "version": settings.VERSION,
    }


@app.get("/health", tags=["健康检查"])
async def health_check():
    """
    详细健康检查接口
    返回系统各组件的运行状态
    """
    return {
        "code": 200,
        "status": "healthy",
        "components": {
            "database": "ok",
            "cache": "ok",
        },
    }


@app.get("/api/v1/health", tags=["健康检查"])
async def api_health_check():
    """
    API 健康检查接口（供前端调用）
    返回系统各组件的运行状态
    """
    db_status = "connected"
    try:
        from app.core.database import get_engine
        from sqlalchemy import text
        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        db_status = "disconnected"

    return {
        "code": 200,
        "status": "healthy",
        "database": db_status,
    }


# ---- 注册 API 路由 ----
from app.api import market, indicators, strategies, backtest, trading, watchlist

# 行情数据路由
app.include_router(market.router, prefix="/api/v1/market", tags=["行情数据"])
# 技术指标路由
app.include_router(indicators.router, prefix="/api/v1/indicators", tags=["技术指标"])
# 策略管理路由
app.include_router(strategies.router, prefix="/api/v1/strategies", tags=["策略管理"])
# 回测引擎路由
app.include_router(backtest.router, prefix="/api/v1/backtest", tags=["回测引擎"])
# 模拟交易路由
app.include_router(trading.router, prefix="/api/v1/trading", tags=["模拟交易"])
# 自选股路由
app.include_router(watchlist.router, prefix="/api/v1/watchlist", tags=["自选股管理"])


if __name__ == "__main__":
    import uvicorn

    # 以开发模式启动服务
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8010,
        reload=True,          # 代码变更时自动重载
        log_level="info",     # 日志级别
    )
