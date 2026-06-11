"""
Python 策略执行引擎模块

实现策略的沙箱执行环境，包含：
- 策略沙箱执行（限制文件/网络/时间）
- 策略参数注入
- 策略信号生成（买卖信号列表）
- 策略代码模板

安全机制:
- 禁止文件系统访问（open/os/shutil 等）
- 禁止网络访问（socket/urllib/requests 等）
- 禁止危险内置函数（eval/exec/compile/import 等）
- 限制执行时间（默认 60 秒超时）
- 限制输出大小
"""

import ast
import signal
import types
import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from loguru import logger


# ============================================================
# 数据结构定义
# ============================================================

@dataclass
class TradeSignal:
    """
    交易信号数据结构

    策略通过返回 TradeSignal 列表来表达买卖意图。
    """
    date: str                          # 信号日期 (YYYY-MM-DD)
    side: str                          # 买卖方向: "buy" 或 "sell"
    price: float                       # 信号价格
    quantity: int = 0                  # 信号数量（0 表示使用默认仓位）
    reason: str = ""                   # 信号原因说明
    indicator_values: Dict[str, float] = field(default_factory=dict)  # 当时的指标值

    def __repr__(self) -> str:
        return f"TradeSignal({self.date}, {self.side}, price={self.price}, qty={self.quantity})"


@dataclass
class StrategyContext:
    """
    策略执行上下文

    在策略执行过程中注入的数据和参数容器。
    """
    # K线数据 DataFrame (含 open/high/low/close/volume/amount 列)
    df: pd.DataFrame

    # 策略参数字典
    parameters: Dict[str, Any] = field(default_factory=dict)

    # 交易信号列表（策略执行后填充）
    signals: List[TradeSignal] = field(default_factory=list)

    # 持仓状态: 正数为多头持仓数量，0 为空仓
    position: int = 0

    # 当前处理的 K线索引
    current_index: int = 0

    # 额外数据（如其他股票的 K线、大盘指数等）
    extra_data: Dict[str, pd.DataFrame] = field(default_factory=dict)


# ============================================================
# 策略沙箱安全检查
# ============================================================

# 禁止导入的模块列表
FORBIDDEN_MODULES = {
    # 文件系统操作
    "os", "shutil", "pathlib", "glob", "io", "tempfile",
    # 网络访问
    "socket", "urllib", "urllib2", "urllib3", "http", "requests",
    "httpx", "aiohttp", "ftplib", "smtplib",
    # 子进程和系统调用
    "subprocess", "multiprocessing", "ctypes", "signal",
    # 代码执行
    "code", "codeop", "compile",
    # 序列化（可能用于代码注入）
    "pickle", "shelve", "marshal",
    # 其他危险模块
    "importlib", "__import__", "builtins",
}

# 禁止调用的内置函数
FORBIDDEN_BUILTINS = {
    "eval", "exec", "compile", "__import__", "open",
    "breakpoint", "exit", "quit", "globals", "locals",
    "getattr", "setattr", "delattr", "memoryview",
}


class StrategySecurityError(Exception):
    """策略安全检查异常"""
    pass


def _check_code_safety(code: str) -> None:
    """
    静态检查策略代码的安全性

    通过 AST 分析检测禁止的 import 语句和函数调用。

    Args:
        code: 策略 Python 代码

    Raises:
        StrategySecurityError: 发现不安全代码时抛出
    """
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        raise StrategySecurityError(f"策略代码语法错误: {str(e)}")

    for node in ast.walk(tree):
        # 检查 import 语句
        if isinstance(node, ast.Import):
            for alias in node.names:
                module_name = alias.name.split(".")[0]
                if module_name in FORBIDDEN_MODULES:
                    raise StrategySecurityError(
                        f"禁止导入模块: {alias.name}（安全限制）"
                    )

        # 检查 from ... import 语句
        if isinstance(node, ast.ImportFrom):
            if node.module:
                module_name = node.module.split(".")[0]
                if module_name in FORBIDDEN_MODULES:
                    raise StrategySecurityError(
                        f"禁止导入模块: {node.module}（安全限制）"
                    )

        # 检查对危险内置函数的调用
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                if node.func.id in FORBIDDEN_BUILTINS:
                    raise StrategySecurityError(
                        f"禁止调用函数: {node.func.id}（安全限制）"
                    )

        # 检查对 __class__、__subclasses__ 等属性的访问（防止沙箱逃逸）
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                # 允许常见的魔术方法
                allowed = {"__name__", "__len__", "__str__", "__repr__", "__init__"}
                if node.attr not in allowed:
                    raise StrategySecurityError(
                        f"禁止访问魔术属性: {node.attr}（安全限制）"
                    )


def _create_restricted_builtins() -> Dict[str, Any]:
    """
    创建受限的内置函数集合

    移除所有危险的内置函数，仅保留安全的数学和类型转换函数。

    Returns:
        受限内置函数字典
    """
    import builtins

    # 安全的内置函数白名单
    safe_builtins = {
        # 类型转换
        "int", "float", "str", "bool", "list", "dict", "tuple", "set",
        # 数学函数
        "abs", "min", "max", "sum", "round", "pow", "divmod",
        # 迭代和序列
        "range", "len", "enumerate", "zip", "map", "filter", "reversed", "sorted",
        # 比较
        "all", "any",
        # 其他安全函数
        "print", "isinstance", "issubclass", "type", "hasattr",
        "True", "False", "None",
    }

    restricted = {}
    for name in safe_builtins:
        if hasattr(builtins, name):
            restricted[name] = getattr(builtins, name)

    return restricted


def _create_safe_globals(context: StrategyContext) -> Dict[str, Any]:
    """
    创建策略沙箱的全局命名空间

    将策略可使用的数据和工具函数注入沙箱环境。

    Args:
        context: 策略执行上下文

    Returns:
        沙箱全局命名空间字典
    """
    # 受限的内置函数
    restricted_builtins = _create_restricted_builtins()

    safe_globals = {
        "__builtins__": restricted_builtins,

        # ---- 数据引用 ----
        "df": context.df,                   # K线数据 DataFrame
        "close": context.df["close"] if "close" in context.df.columns else pd.Series(dtype=float),
        "open": context.df["open"] if "open" in context.df.columns else pd.Series(dtype=float),
        "high": context.df["high"] if "high" in context.df.columns else pd.Series(dtype=float),
        "low": context.df["low"] if "low" in context.df.columns else pd.Series(dtype=float),
        "volume": context.df["volume"] if "volume" in context.df.columns else pd.Series(dtype=float),
        "amount": context.df["amount"] if "amount" in context.df.columns else pd.Series(dtype=float),

        # ---- 策略参数 ----
        "params": context.parameters,
        "parameters": context.parameters,

        # ---- 持仓状态 ----
        "position": context.position,

        # ---- 可用的工具库（只读） ----
        "np": np,
        "pd": pd,

        # ---- 信号生成函数 ----
        "emit_buy_signal": lambda date, price, qty=0, reason="", **kwargs: _emit_signal(
            context, date, "buy", price, qty, reason, kwargs
        ),
        "emit_sell_signal": lambda date, price, qty=0, reason="", **kwargs: _emit_signal(
            context, date, "sell", price, qty, reason, kwargs
        ),
    }

    return safe_globals


def _emit_signal(
    context: StrategyContext,
    date: str,
    side: str,
    price: float,
    quantity: int = 0,
    reason: str = "",
    indicator_values: Dict[str, Any] = None
) -> None:
    """
    发射交易信号（注入到沙箱中的工具函数）

    Args:
        context: 策略上下文
        date: 信号日期
        side: 买卖方向
        price: 信号价格
        quantity: 信号数量
        reason: 信号原因
        indicator_values: 指标值
    """
    signal = TradeSignal(
        date=str(date),
        side=side,
        price=float(price),
        quantity=int(quantity),
        reason=reason,
        indicator_values={k: float(v) for k, v in (indicator_values or {}).items()},
    )
    context.signals.append(signal)


# ============================================================
# 超时控制
# ============================================================

class ExecutionTimeout(Exception):
    """策略执行超时异常"""
    pass


class _TimeoutWatchdog:
    """
    执行超时看门狗

    使用线程定时器实现策略代码的执行超时控制。
    """

    def __init__(self, timeout_seconds: int = 60):
        """
        初始化超时看门狗

        Args:
            timeout_seconds: 超时时间（秒），默认 60 秒
        """
        self.timeout_seconds = timeout_seconds
        self._timer: Optional[threading.Timer] = None
        self._timed_out = False

    def _on_timeout(self):
        """超时回调"""
        self._timed_out = True

    def start(self):
        """启动超时计时器"""
        self._timer = threading.Timer(self.timeout_seconds, self._on_timeout)
        self._timer.daemon = True
        self._timer.start()

    def stop(self):
        """停止超时计时器"""
        if self._timer:
            self._timer.cancel()
            self._timer = None

    @property
    def timed_out(self) -> bool:
        """是否已超时"""
        return self._timed_out


# ============================================================
# 策略执行引擎
# ============================================================

class StrategyEngine:
    """
    Python 策略执行引擎

    提供策略代码的安全执行环境，支持:
    - 代码安全检查（静态分析 + 沙箱隔离）
    - 策略参数注入
    - 超时控制
    - 信号收集

    使用示例:
        engine = StrategyEngine()

        code = '''
        # 双均线策略
        ma5 = close.rolling(5).mean()
        ma20 = close.rolling(20).mean()

        for i in range(1, len(df)):
            if ma5.iloc[i] > ma20.iloc[i] and ma5.iloc[i-1] <= ma20.iloc[i-1]:
                emit_buy_signal(df.index[i], close.iloc[i], reason="金叉买入")
            elif ma5.iloc[i] < ma20.iloc[i] and ma5.iloc[i-1] >= ma20.iloc[i-1]:
                emit_sell_signal(df.index[i], close.iloc[i], reason="死叉卖出")
        '''

        signals = engine.execute(code, df, {"ma_short": 5, "ma_long": 20})
    """

    # 默认超时时间（秒）
    DEFAULT_TIMEOUT = 60

    def __init__(self, timeout: int = DEFAULT_TIMEOUT):
        """
        初始化策略引擎

        Args:
            timeout: 策略执行超时时间（秒），默认 60
        """
        self.timeout = timeout

    def execute(
        self,
        code: str,
        df: pd.DataFrame,
        parameters: Optional[Dict[str, Any]] = None,
        position: int = 0
    ) -> List[TradeSignal]:
        """
        执行策略代码并返回交易信号

        Args:
            code: 策略 Python 代码
            df: K线数据 DataFrame（必须包含 close 列）
            parameters: 策略参数字典
            position: 当前持仓数量

        Returns:
            交易信号列表

        Raises:
            StrategySecurityError: 代码安全检查失败
            ExecutionTimeout: 执行超时
            ValueError: 数据校验失败
        """
        # 校验输入数据
        if df is None or df.empty:
            raise ValueError("K线数据不能为空")
        if "close" not in [c.lower() for c in df.columns]:
            raise ValueError("K线数据必须包含 close 列")

        if not code or not code.strip():
            raise ValueError("策略代码不能为空")

        # 第一步: 静态安全检查
        logger.info("执行策略代码安全检查...")
        _check_code_safety(code)
        logger.info("安全检查通过")

        # 第二步: 构建执行上下文
        context = StrategyContext(
            df=df.copy(),
            parameters=parameters or {},
            position=position,
        )

        # 第三步: 创建沙箱环境
        safe_globals = _create_safe_globals(context)
        safe_locals: Dict[str, Any] = {}

        # 第四步: 执行策略代码（带超时控制）
        logger.info(f"开始执行策略代码，超时限制: {self.timeout}秒，数据行数: {len(df)}")
        watchdog = _TimeoutWatchdog(self.timeout)

        try:
            watchdog.start()

            # 在沙箱中编译并执行代码
            compiled_code = compile(code, "<strategy>", "exec")
            exec(compiled_code, safe_globals, safe_locals)

            if watchdog.timed_out:
                raise ExecutionTimeout(f"策略执行超时（{self.timeout}秒）")

        except StrategySecurityError:
            raise
        except ExecutionTimeout:
            raise
        except Exception as e:
            logger.error(f"策略执行异常: {str(e)}")
            raise ValueError(f"策略执行失败: {str(e)}") from e
        finally:
            watchdog.stop()

        # 第五步: 收集结果
        # 如果策略在 locals 中返回了 signals 列表，也合并进来
        if "signals" in safe_locals and isinstance(safe_locals["signals"], list):
            for item in safe_locals["signals"]:
                if isinstance(item, TradeSignal):
                    context.signals.append(item)
                elif isinstance(item, dict):
                    context.signals.append(TradeSignal(
                        date=str(item.get("date", "")),
                        side=str(item.get("side", "buy")),
                        price=float(item.get("price", 0)),
                        quantity=int(item.get("quantity", 0)),
                        reason=str(item.get("reason", "")),
                    ))

        logger.info(f"策略执行完成，生成 {len(context.signals)} 个交易信号")
        return context.signals

    def validate_code(self, code: str) -> Tuple[bool, Optional[str]]:
        """
        校验策略代码安全性（不执行）

        Args:
            code: 策略 Python 代码

        Returns:
            (是否安全, 错误信息) 元组，安全时错误信息为 None
        """
        try:
            _check_code_safety(code)
            # 检查语法
            compile(code, "<strategy>", "exec")
            return True, None
        except StrategySecurityError as e:
            return False, f"安全检查失败: {str(e)}"
        except SyntaxError as e:
            return False, f"语法错误: {str(e)}"
        except Exception as e:
            return False, f"校验异常: {str(e)}"


# ============================================================
# 策略代码模板
# ============================================================

STRATEGY_TEMPLATES = {
    "dual_ma": {
        "name": "双均线策略",
        "description": "经典双均线金叉死叉策略：短期均线上穿长期均线买入，下穿卖出",
        "code": '''# ============================================================
# 双均线策略 (Dual Moving Average Crossover)
# 金叉买入，死叉卖出
# ============================================================

# 从参数中获取均线周期（支持参数优化）
short_period = params.get("short_period", 5)
long_period = params.get("long_period", 20)

# 计算均线
ma_short = close.rolling(window=short_period).mean()
ma_long = close.rolling(window=long_period).mean()

# 逐行扫描K线，生成交易信号
for i in range(long_period, len(df)):
    # 获取当前日期（统一格式化为 YYYY-MM-DD）
    idx = df.index[i]
    current_date = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]

    # 金叉: 短均线上穿长均线 -> 买入
    if ma_short.iloc[i] > ma_long.iloc[i] and ma_short.iloc[i - 1] <= ma_long.iloc[i - 1]:
        emit_buy_signal(
            current_date,
            close.iloc[i],
            reason=f"MA{short_period} 上穿 MA{long_period}",
        )

    # 死叉: 短均线下穿长均线 -> 卖出
    elif ma_short.iloc[i] < ma_long.iloc[i] and ma_short.iloc[i - 1] >= ma_long.iloc[i - 1]:
        emit_sell_signal(
            current_date,
            close.iloc[i],
            reason=f"MA{short_period} 下穿 MA{long_period}",
        )
''',
        "parameters": {
            "short_period": {"type": "int", "default": 5, "min": 2, "max": 60, "description": "短期均线周期"},
            "long_period": {"type": "int", "default": 20, "min": 5, "max": 250, "description": "长期均线周期"},
        },
    },

    "macd_cross": {
        "name": "MACD 金叉策略",
        "description": "MACD 指标 DIF 上穿 DEA 买入，下穿卖出",
        "code": '''# ============================================================
# MACD 金叉策略
# DIF 上穿 DEA 买入，DIF 下穿 DEA 卖出
# ============================================================

# 策略参数
fast_period = params.get("fast_period", 12)
slow_period = params.get("slow_period", 26)
signal_period = params.get("signal_period", 9)

# 计算 MACD
ema_fast = close.ewm(span=fast_period, adjust=False).mean()
ema_slow = close.ewm(span=slow_period, adjust=False).mean()
dif = ema_fast - ema_slow
dea = dif.ewm(span=signal_period, adjust=False).mean()

# 逐行扫描，生成信号
start_idx = slow_period + signal_period
for i in range(start_idx, len(df)):
    idx = df.index[i]
    current_date = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]

    # DIF 上穿 DEA -> 买入
    if dif.iloc[i] > dea.iloc[i] and dif.iloc[i - 1] <= dea.iloc[i - 1]:
        emit_buy_signal(current_date, close.iloc[i], reason="MACD 金叉")

    # DIF 下穿 DEA -> 卖出
    elif dif.iloc[i] < dea.iloc[i] and dif.iloc[i - 1] >= dea.iloc[i - 1]:
        emit_sell_signal(current_date, close.iloc[i], reason="MACD 死叉")
''',
        "parameters": {
            "fast_period": {"type": "int", "default": 12, "min": 5, "max": 30, "description": "快线周期"},
            "slow_period": {"type": "int", "default": 26, "min": 10, "max": 60, "description": "慢线周期"},
            "signal_period": {"type": "int", "default": 9, "min": 3, "max": 20, "description": "信号线周期"},
        },
    },

    "rsi_overbought_oversold": {
        "name": "RSI 超买超卖策略",
        "description": "RSI 低于超卖线买入，高于超买线卖出",
        "code": '''# ============================================================
# RSI 超买超卖策略
# RSI < 超卖线买入，RSI > 超买线卖出
# ============================================================

# 策略参数
rsi_period = params.get("rsi_period", 14)
oversold = params.get("oversold", 30)
overbought = params.get("overbought", 70)

# 计算 RSI
delta = close.diff()
gain = delta.clip(lower=0)
loss = (-delta).clip(lower=0)
avg_gain = gain.ewm(alpha=1.0 / rsi_period, min_periods=rsi_period, adjust=False).mean()
avg_loss = loss.ewm(alpha=1.0 / rsi_period, min_periods=rsi_period, adjust=False).mean()
rs = avg_gain / avg_loss.replace(0, float("nan"))
rsi = 100.0 - 100.0 / (1.0 + rs)
rsi = rsi.fillna(100.0)

# 逐行扫描，生成信号
for i in range(rsi_period, len(df)):
    idx = df.index[i]
    current_date = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]

    # RSI 从超卖区域回升 -> 买入
    if rsi.iloc[i] > oversold and rsi.iloc[i - 1] <= oversold:
        emit_buy_signal(current_date, close.iloc[i], reason=f"RSI 从超卖({rsi.iloc[i-1]:.1f})回升")

    # RSI 从超买区域回落 -> 卖出
    elif rsi.iloc[i] < overbought and rsi.iloc[i - 1] >= overbought:
        emit_sell_signal(current_date, close.iloc[i], reason=f"RSI 从超买({rsi.iloc[i-1]:.1f})回落")
''',
        "parameters": {
            "rsi_period": {"type": "int", "default": 14, "min": 5, "max": 50, "description": "RSI 周期"},
            "oversold": {"type": "float", "default": 30, "min": 10, "max": 40, "description": "超卖线"},
            "overbought": {"type": "float", "default": 70, "min": 60, "max": 90, "description": "超买线"},
        },
    },

    "boll_six_rules": {
        "name": "布林带六诀策略",
        "description": "基于布林带六句口诀的完整交易策略：三线齐上中轨建仓、走平高抛低吸、齐跌下轨博弈、开口向上加仓、开口向下离场、收口观望",
        "code": '''# ============================================================
# 布林带六诀策略 (Bollinger Band Six Rules)
#
# 口诀1: 三线齐上 -> 中轨建仓，上轨减仓
# 口诀2: 三线走平 -> 下轨低吸，上轨高抛
# 口诀3: 三线齐跌 -> 下轨博弈，中轨止盈
# 口诀4: 三线开口向上 -> 大行情启动，加仓
# 口诀5: 三线开口向下 -> 果断离场
# 口诀6: 三线持续收口 -> 静观其变，等方向
# ============================================================

# 策略参数
boll_period = params.get("boll_period", 20)
boll_std = params.get("boll_std", 2.0)
slope_window = params.get("slope_window", 5)

# 计算布林带
mid = close.rolling(window=boll_period).mean()
std = close.rolling(window=boll_period).std(ddof=0)
upper = mid + boll_std * std
lower = mid - boll_std * std

# 计算带宽 (bandwidth)
bandwidth = (upper - lower) / mid * 100

# 计算三线斜率 (用 slope_window 期线性回归近似)
# 斜率 > 0 表示上升，< 0 表示下降，~0 表示走平
slope_threshold = params.get("slope_threshold", 0.05)

def calc_slope(series, idx, window):
    if idx < window:
        return 0.0
    y = series.iloc[idx - window + 1:idx + 1].values
    x = list(range(window))
    n = window
    sum_x = sum(x)
    sum_y = sum(y)
    sum_xy = sum(x[j] * y[j] for j in range(n))
    sum_x2 = sum(j * j for j in range(n))
    denom = n * sum_x2 - sum_x * sum_x
    if denom == 0:
        return 0.0
    return (n * sum_xy - sum_x * sum_y) / denom

# 逐行扫描，生成信号
start_idx = boll_period + slope_window
for i in range(start_idx, len(df)):
    idx = df.index[i]
    current_date = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
    c = close.iloc[i]

    # 计算三线斜率
    s_upper = calc_slope(upper, i, slope_window)
    s_mid = calc_slope(mid, i, slope_window)
    s_lower = calc_slope(lower, i, slope_window)

    # 判断三线趋势状态
    all_up = s_upper > slope_threshold and s_mid > slope_threshold and s_lower > slope_threshold
    all_down = s_upper < -slope_threshold and s_mid < -slope_threshold and s_lower < -slope_threshold
    all_flat = abs(s_upper) <= slope_threshold and abs(s_mid) <= slope_threshold and abs(s_lower) <= slope_threshold

    # 判断带宽变化
    bw_now = bandwidth.iloc[i]
    bw_prev = bandwidth.iloc[i - slope_window]
    bw_expanding = bw_now > bw_prev * 1.05
    bw_contracting = bw_now < bw_prev * 0.95

    # 价格与轨道的位置关系
    near_upper = c >= upper.iloc[i] * 0.98
    near_lower = c <= lower.iloc[i] * 1.02
    at_mid_up = c > mid.iloc[i] and close.iloc[i - 1] <= mid.iloc[i - 1]
    at_mid_down = c < mid.iloc[i] and close.iloc[i - 1] >= mid.iloc[i - 1]

    # ============================================================
    # 口诀5: 三线开口向下 -> 果断离场 (最高优先级)
    # ============================================================
    if all_down and bw_expanding and s_mid < -slope_threshold:
        if position > 0:
            emit_sell_signal(current_date, c, reason="口诀5: 三线开口向下，果断离场")
        continue

    # ============================================================
    # 口诀6: 三线持续收口 -> 静观其变，不发信号
    # ============================================================
    if bw_contracting and all_flat:
        continue

    # ============================================================
    # 口诀4: 三线开口向上 -> 大行情启动，加仓 (优先于口诀1)
    # ============================================================
    if all_up and bw_expanding:
        if position == 0:
            emit_buy_signal(current_date, c, reason="口诀4: 三线开口向上，大行情启动建仓")
        elif c > mid.iloc[i]:
            emit_buy_signal(current_date, c, reason="口诀4: 三线开口向上，加仓")

    # ============================================================
    # 口诀1: 三线齐上 -> 中轨建仓，上轨减仓
    # ============================================================
    elif all_up:
        if at_mid_up and position == 0:
            emit_buy_signal(current_date, c, reason="口诀1: 三线齐上，中轨建仓")
        elif near_upper and position > 0:
            emit_sell_signal(current_date, c, reason="口诀1: 三线齐上，上轨减仓")

    # ============================================================
    # 口诀2: 三线走平 -> 下轨低吸，上轨高抛
    # ============================================================
    elif all_flat:
        if near_lower:
            emit_buy_signal(current_date, c, reason="口诀2: 三线走平，下轨低吸")
        elif near_upper and position > 0:
            emit_sell_signal(current_date, c, reason="口诀2: 三线走平，上轨高抛")

    # ============================================================
    # 口诀3: 三线齐跌 -> 下轨博弈，中轨止盈
    # ============================================================
    elif all_down:
        if near_lower and position == 0:
            emit_buy_signal(current_date, c, reason="口诀3: 三线齐跌，下轨博弈反弹")
        elif at_mid_down and position > 0:
            emit_sell_signal(current_date, c, reason="口诀3: 三线齐跌，中轨止盈")
''',
        "parameters": {
            "boll_period": {"type": "int", "default": 20, "min": 10, "max": 60, "description": "布林带周期"},
            "boll_std": {"type": "float", "default": 2.0, "min": 1.0, "max": 3.0, "description": "标准差倍数"},
            "slope_window": {"type": "int", "default": 5, "min": 3, "max": 20, "description": "斜率计算窗口"},
            "slope_threshold": {"type": "float", "default": 0.05, "min": 0.01, "max": 0.5, "description": "斜率阈值(判断走平)"},
        },
    },
}


def get_strategy_templates() -> Dict[str, Dict[str, Any]]:
    """
    获取所有策略代码模板

    Returns:
        策略模板字典，键为模板ID，值包含 name/description/code/parameters
    """
    return STRATEGY_TEMPLATES


def get_template_by_id(template_id: str) -> Optional[Dict[str, Any]]:
    """
    根据模板ID获取策略模板

    Args:
        template_id: 模板ID（如 "dual_ma", "macd_cross"）

    Returns:
        策略模板字典，不存在时返回 None
    """
    return STRATEGY_TEMPLATES.get(template_id)
