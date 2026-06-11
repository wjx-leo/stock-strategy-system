"""
统一数据管理器模块

提供统一的数据访问接口，整合所有数据源客户端，
并实现数据源容灾降级策略。
"""

from app.data.data.data_manager import get_data_manager, DataManager

__all__ = [
    "get_data_manager",
    "DataManager",
]
