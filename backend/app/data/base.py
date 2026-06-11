"""
数据源基类模块

提供所有数据源的抽象基类，包含：
- 通用的 HTTP 请求方法（带 User-Agent、超时、重试机制）
- 内存缓存装饰器，避免重复请求
- 市场前缀转换工具方法
"""

import time
import hashlib
import functools
from abc import ABC, abstractmethod
from typing import Any, Optional, Dict
from datetime import datetime

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from loguru import logger


# ==================== 缓存实现 ====================

class MemoryCache:
    """
    基于内存的简单缓存实现
    
    使用字典存储缓存数据，支持 TTL（过期时间）机制
    适用于数据源层的短期缓存需求
    """
    
    def __init__(self):
        # 缓存存储：key -> (value, expire_timestamp)
        self._cache: Dict[str, tuple] = {}
    
    def get(self, key: str) -> Optional[Any]:
        """
        获取缓存值
        
        Args:
            key: 缓存键
            
        Returns:
            缓存值，如果不存在或已过期则返回 None
        """
        if key in self._cache:
            value, expire_time = self._cache[key]
            # 检查是否过期
            if time.time() < expire_time:
                return value
            else:
                # 已过期，删除缓存
                del self._cache[key]
        return None
    
    def set(self, key: str, value: Any, ttl: int = 300):
        """
        设置缓存值
        
        Args:
            key: 缓存键
            value: 缓存值
            ttl: 过期时间（秒），默认 300 秒（5 分钟）
        """
        expire_time = time.time() + ttl
        self._cache[key] = (value, expire_time)
    
    def clear(self):
        """清空所有缓存"""
        self._cache.clear()
    
    def remove_expired(self):
        """清理所有过期的缓存项"""
        current_time = time.time()
        expired_keys = [
            key for key, (_, expire_time) in self._cache.items()
            if current_time >= expire_time
        ]
        for key in expired_keys:
            del self._cache[key]


# 全局缓存实例
_cache = MemoryCache()


def cached(ttl: int = 300, key_prefix: str = ""):
    """
    缓存装饰器
    
    用于缓存数据源方法的返回结果，避免重复请求
    
    Args:
        ttl: 缓存过期时间（秒），默认 300 秒
        key_prefix: 缓存键前缀，用于区分不同数据源
        
    使用示例:
        @cached(ttl=60, key_prefix="tencent")
        def get_quote(self, code: str):
            ...
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            # 生成缓存键：前缀 + 函数名 + 参数哈希
            # 排除 self 参数，因为它不适合做缓存键的一部分
            cache_args = args[1:] if args else ()
            key_data = f"{key_prefix}:{func.__name__}:{str(cache_args)}:{str(sorted(kwargs.items()))}"
            cache_key = hashlib.md5(key_data.encode()).hexdigest()
            
            # 尝试从缓存获取
            cached_value = _cache.get(cache_key)
            if cached_value is not None:
                logger.debug(f"缓存命中: {func.__name__}")
                return cached_value
            
            # 缓存未命中，执行函数
            result = func(*args, **kwargs)
            
            # 将结果存入缓存
            _cache.set(cache_key, result, ttl)
            logger.debug(f"缓存写入: {func.__name__}, TTL={ttl}s")
            
            return result
        return wrapper
    return decorator


# ==================== 数据源基类 ====================

class DataSourceBase(ABC):
    """
    数据源抽象基类
    
    所有数据源客户端都应继承此类，并实现抽象方法
    提供通用的 HTTP 请求能力，支持自动重试和超时控制
    """
    
    # 默认 User-Agent，模拟浏览器请求
    DEFAULT_USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
    
    # 默认请求超时时间（秒）
    DEFAULT_TIMEOUT = 10
    
    # 默认重试次数
    DEFAULT_RETRY_COUNT = 3
    
    def __init__(self):
        """
        初始化数据源基类
        
        创建带有重试机制的 HTTP Session
        """
        self._session = self._create_session()
    
    def _create_session(self) -> requests.Session:
        """
        创建带有重试机制的 HTTP Session
        
        Returns:
            配置好的 requests.Session 对象
        """
        session = requests.Session()
        
        # 配置重试策略
        retry_strategy = Retry(
            total=self.DEFAULT_RETRY_COUNT,  # 最大重试次数
            backoff_factor=0.5,  # 重试间隔因子：0.5, 1, 2 秒递增
            status_forcelist=[429, 500, 502, 503, 504],  # 触发重试的 HTTP 状态码
            allowed_methods=["GET", "POST"],  # 允许重试的请求方法
        )
        
        # 创建适配器并挂载到 session
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        
        # 设置默认请求头
        session.headers.update({
            "User-Agent": self.DEFAULT_USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
        })
        
        return session
    
    def request(
        self,
        method: str,
        url: str,
        params: Optional[Dict] = None,
        data: Optional[Dict] = None,
        json_data: Optional[Dict] = None,
        timeout: Optional[int] = None,
        headers: Optional[Dict] = None,
        **kwargs
    ) -> requests.Response:
        """
        发送 HTTP 请求
        
        封装 requests 请求，提供统一的错误处理和日志记录
        
        Args:
            method: 请求方法（GET/POST）
            url: 请求 URL
            params: URL 查询参数
            data: 表单数据
            json_data: JSON 请求体
            timeout: 超时时间（秒），默认使用 DEFAULT_TIMEOUT
            headers: 额外的请求头
            **kwargs: 其他 requests 参数
            
        Returns:
            requests.Response 对象
            
        Raises:
            requests.RequestException: 请求失败时抛出异常
        """
        timeout = timeout or self.DEFAULT_TIMEOUT
        
        try:
            logger.debug(f"发起请求: {method} {url}")
            
            response = self._session.request(
                method=method,
                url=url,
                params=params,
                data=data,
                json=json_data,
                timeout=timeout,
                headers=headers,
                **kwargs
            )
            
            # 检查响应状态
            response.raise_for_status()
            
            logger.debug(f"请求成功: {method} {url}, 状态码={response.status_code}")
            return response
            
        except requests.exceptions.Timeout:
            logger.error(f"请求超时: {method} {url}, 超时时间={timeout}s")
            raise
        except requests.exceptions.ConnectionError:
            logger.error(f"连接失败: {method} {url}")
            raise
        except requests.exceptions.HTTPError as e:
            logger.error(f"HTTP 错误: {method} {url}, 状态码={e.response.status_code}")
            raise
        except requests.exceptions.RequestException as e:
            logger.error(f"请求异常: {method} {url}, 错误={str(e)}")
            raise
    
    def get(self, url: str, params: Optional[Dict] = None, **kwargs) -> requests.Response:
        """
        发送 GET 请求
        
        Args:
            url: 请求 URL
            params: URL 查询参数
            **kwargs: 其他请求参数
            
        Returns:
            requests.Response 对象
        """
        return self.request("GET", url, params=params, **kwargs)
    
    def post(self, url: str, data: Optional[Dict] = None, json_data: Optional[Dict] = None, **kwargs) -> requests.Response:
        """
        发送 POST 请求
        
        Args:
            url: 请求 URL
            data: 表单数据
            json_data: JSON 请求体
            **kwargs: 其他请求参数
            
        Returns:
            requests.Response 对象
        """
        return self.request("POST", url, data=data, json_data=json_data, **kwargs)
    
    @staticmethod
    def get_prefix(code: str) -> str:
        """
        根据股票代码获取市场前缀
        
        规则：
        - 以 6 开头：上海市场（A股），前缀 sh
        - 以 5 开头：上海市场（ETF/基金），前缀 sh
        - 以 0 或 3 开头：深圳市场（A股），前缀 sz
        - 以 1 开头：深圳市场（ETF/基金），前缀 sz
        - 以 8、4 或 9 开头：北京市场，前缀 bj
        
        Args:
            code: 6 位股票代码
            
        Returns:
            市场前缀字符串："sh", "sz" 或 "bj"
            
        Raises:
            ValueError: 当代码无法识别市场时抛出
        """
        if not code or not code.isdigit() or len(code) != 6:
            raise ValueError(f"无效的股票代码: {code}，必须为 6 位数字")
        
        first_char = code[0]
        
        if first_char in ("6", "5"):
            return "sh"
        elif first_char in ("0", "3", "1"):
            return "sz"
        elif first_char in ("8", "4", "9"):
            return "bj"
        else:
            raise ValueError(f"无法识别的股票代码前缀: {code}，首字符为 {first_char}")
    
    @staticmethod
    def get_market(code: str) -> int:
        """
        根据股票代码获取市场编号（用于 mootdx）
        
        Args:
            code: 6 位股票代码
            
        Returns:
            市场编号：0=深圳, 1=上海
        """
        prefix = DataSourceBase.get_prefix(code)
        return 1 if prefix == "sh" else 0
    
    @staticmethod
    def format_code_with_prefix(code: str) -> str:
        """
        将股票代码格式化为带市场前缀的形式
        
        Args:
            code: 6 位股票代码
            
        Returns:
            带前缀的代码，如 "sh600000", "sz000001"
        """
        prefix = DataSourceBase.get_prefix(code)
        return f"{prefix}{code}"
    
    @abstractmethod
    def connect(self):
        """
        建立数据源连接（抽象方法）
        
        子类必须实现此方法，用于初始化与数据源的连接
        """
        pass
    
    @abstractmethod
    def disconnect(self):
        """
        断开数据源连接（抽象方法）
        
        子类必须实现此方法，用于清理资源
        """
        pass
    
    def __enter__(self):
        """支持 with 语句的上下文管理器入口"""
        self.connect()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """支持 with 语句的上下文管理器出口"""
        self.disconnect()
        return False  # 不抑制异常
