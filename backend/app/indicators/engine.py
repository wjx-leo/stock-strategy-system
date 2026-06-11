"""
技术指标计算引擎模块

实现内置技术指标的计算逻辑，所有函数接收 pandas DataFrame（含 open/high/low/close/volume 列），
返回计算结果 DataFrame 或 Series。

支持的指标：
- MA: 简单移动平均线
- EMA: 指数移动平均线
- SMA: 中国式移动平均（通达信风格）
- MACD: 指数平滑异同移动平均线
- RSI: 相对强弱指标
- BOLL: 布林带
- KDJ: 随机指标
- VOL: 成交量均线
"""

import numpy as np
import pandas as pd
from loguru import logger


# ============================================================
# 数据验证工具函数
# ============================================================

def _validate_dataframe(df: pd.DataFrame, required_columns: list[str] | None = None) -> None:
    """
    校验输入 DataFrame 的格式

    Args:
        df: 待校验的 DataFrame
        required_columns: 必须包含的列名列表，默认检查 open/high/low/close/volume

    Raises:
        ValueError: DataFrame 为空或缺少必要列
    """
    if df is None or df.empty:
        raise ValueError("输入数据不能为空")

    if required_columns is None:
        required_columns = ["open", "high", "low", "close", "volume"]

    # 将列名统一转为小写进行比较
    actual_columns = [col.lower() for col in df.columns]
    for col in required_columns:
        if col.lower() not in actual_columns:
            raise ValueError(f"输入数据缺少必要列: {col}，实际列: {list(df.columns)}")


def _get_series(df: pd.DataFrame, column_name: str) -> pd.Series:
    """
    从 DataFrame 中安全获取指定列的 Series

    支持列名大小写不敏感匹配（close/Close/CLOSE 均可）

    Args:
        df: 数据 DataFrame
        column_name: 列名（小写）

    Returns:
        对应列的 Series
    """
    # 尝试精确匹配
    if column_name in df.columns:
        return df[column_name]
    # 尝试大小写不敏感匹配
    for col in df.columns:
        if col.lower() == column_name:
            return df[col]
    raise ValueError(f"列 '{column_name}' 不存在于 DataFrame 中")


# ============================================================
# MA - 简单移动平均线
# ============================================================

def calculate_ma(df: pd.DataFrame, period: int = 20, column: str = "close") -> pd.Series:
    """
    计算简单移动平均线 (Simple Moving Average)

    MA(N) = (C1 + C2 + ... + CN) / N

    Args:
        df: 包含 OHLCV 数据的 DataFrame
        period: 移动平均周期，默认 20
        column: 计算所用列名，默认 close（收盘价）

    Returns:
        MA 值的 Series
    """
    _validate_dataframe(df, [column])
    series = _get_series(df, column)

    if period <= 0:
        raise ValueError(f"MA 周期必须为正整数，当前值: {period}")
    if period > len(series):
        logger.warning(f"MA 周期({period})大于数据长度({len(series)})，结果将全为 NaN")

    result = series.rolling(window=period, min_periods=1).mean()
    result.name = f"MA{period}"
    return result


# ============================================================
# EMA - 指数移动平均线
# ============================================================

def calculate_ema(df: pd.DataFrame, period: int = 20, column: str = "close") -> pd.Series:
    """
    计算指数移动平均线 (Exponential Moving Average)

    EMA(N) = 前一日EMA * (N-1)/(N+1) + 今日收盘价 * 2/(N+1)
    注意: pandas ewm 的 span 参数对应关系为 alpha = 2/(span+1)

    Args:
        df: 包含 OHLCV 数据的 DataFrame
        period: 指数移动平均周期，默认 20
        column: 计算所用列名，默认 close

    Returns:
        EMA 值的 Series
    """
    _validate_dataframe(df, [column])
    series = _get_series(df, column)

    if period <= 0:
        raise ValueError(f"EMA 周期必须为正整数，当前值: {period}")

    # ewm(span=period) 对应 alpha = 2/(period+1)，与通达信 EMA 计算方式一致
    result = series.ewm(span=period, adjust=False).mean()
    result.name = f"EMA{period}"
    return result


# ============================================================
# SMA - 中国式移动平均（通达信风格）
# ============================================================

def calculate_sma(df: pd.DataFrame, period: int = 20, weight: int = 1, column: str = "close") -> pd.Series:
    """
    计算中国式移动平均线 (通达信 SMA 函数)

    SMA(X, N, M) = (X * M + 前一日SMA * (N - M)) / N

    与 EMA 的区别: SMA 允许自定义权重 M，而 EMA 的 M 固定为 2

    Args:
        df: 包含 OHLCV 数据的 DataFrame
        period: 移动平均周期 N，默认 20
        weight: 权重 M，默认 1
        column: 计算所用列名，默认 close

    Returns:
        SMA 值的 Series
    """
    _validate_dataframe(df, [column])
    series = _get_series(df, column).astype(float)

    if period <= 0:
        raise ValueError(f"SMA 周期必须为正整数，当前值: {period}")
    if weight <= 0 or weight > period:
        raise ValueError(f"SMA 权重必须在 1 到 {period} 之间，当前值: {weight}")

    # 逐行递推计算: sma[i] = (series[i] * weight + sma[i-1] * (period - weight)) / period
    result = np.zeros(len(series))
    result[0] = series.iloc[0]

    for i in range(1, len(series)):
        result[i] = (series.iloc[i] * weight + result[i - 1] * (period - weight)) / period

    return pd.Series(result, index=series.index, name=f"SMA{period}_{weight}")


# ============================================================
# MACD - 指数平滑异同移动平均线
# ============================================================

def calculate_macd(
    df: pd.DataFrame,
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9,
    column: str = "close"
) -> pd.DataFrame:
    """
    计算 MACD 指标 (Moving Average Convergence Divergence)

    - DIF = EMA(fast) - EMA(slow)    快线与慢线之差
    - DEA = EMA(DIF, signal)          DIF 的信号线
    - MACD柱 = 2 * (DIF - DEA)       柱状图（通达信风格乘以2）

    Args:
        df: 包含 OHLCV 数据的 DataFrame
        fast_period: 快线周期，默认 12
        slow_period: 慢线周期，默认 26
        signal_period: 信号线周期，默认 9
        column: 计算所用列名，默认 close

    Returns:
        包含 DIF/DEA/MACD 三列的 DataFrame
    """
    _validate_dataframe(df, [column])
    series = _get_series(df, column)

    if fast_period <= 0 or slow_period <= 0 or signal_period <= 0:
        raise ValueError("MACD 所有周期参数必须为正整数")
    if fast_period >= slow_period:
        raise ValueError("快线周期必须小于慢线周期")

    # 计算快慢 EMA
    ema_fast = series.ewm(span=fast_period, adjust=False).mean()
    ema_slow = series.ewm(span=slow_period, adjust=False).mean()

    # DIF = 快线 - 慢线
    dif = ema_fast - ema_slow

    # DEA = DIF 的 EMA
    dea = dif.ewm(span=signal_period, adjust=False).mean()

    # MACD 柱状图（通达信风格: 乘以 2）
    macd_bar = 2 * (dif - dea)

    result = pd.DataFrame({
        "DIF": dif,
        "DEA": dea,
        "MACD": macd_bar,
    }, index=df.index)

    return result


# ============================================================
# RSI - 相对强弱指标
# ============================================================

def calculate_rsi(df: pd.DataFrame, period: int = 14, column: str = "close") -> pd.Series:
    """
    计算 RSI 指标 (Relative Strength Index)

    RSI = 100 * 上涨平均值 / (上涨平均值 + 下降平均值)

    采用 Wilder 平滑方法（与通达信一致）:
    - 上涨平均值 = (前一日上涨平均值 * (N-1) + 今日涨幅) / N
    - 下降平均值 = (前一日下降平均值 * (N-1) + 今日跌幅) / N

    Args:
        df: 包含 OHLCV 数据的 DataFrame
        period: RSI 周期，默认 14
        column: 计算所用列名，默认 close

    Returns:
        RSI 值的 Series（取值范围 0-100）
    """
    _validate_dataframe(df, [column])
    series = _get_series(df, column)

    if period <= 0:
        raise ValueError(f"RSI 周期必须为正整数，当前值: {period}")

    # 计算价格变化
    delta = series.diff()

    # 分离上涨和下跌
    gain = delta.clip(lower=0)
    loss = (-delta).clip(lower=0)

    # 使用 Wilder 平滑（与 pandas ewm alpha=1/period 等价）
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    # 避免除零错误
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100.0 - 100.0 / (1.0 + rs)

    # 当 avg_loss 为 0 时，RSI 应为 100（全涨）
    rsi = rsi.fillna(100.0)

    rsi.name = f"RSI{period}"
    return rsi


# ============================================================
# BOLL - 布林带
# ============================================================

def calculate_boll(
    df: pd.DataFrame,
    period: int = 20,
    std_dev: float = 2.0,
    column: str = "close"
) -> pd.DataFrame:
    """
    计算布林带指标 (Bollinger Bands)

    - 中轨 (MID) = MA(N)
    - 上轨 (UPPER) = MID + K * STD(CLOSE, N)
    - 下轨 (LOWER) = MID - K * STD(CLOSE, N)

    其中 STD 为总体标准差（ddof=0，与通达信一致）

    Args:
        df: 包含 OHLCV 数据的 DataFrame
        period: 移动平均周期，默认 20
        std_dev: 标准差倍数 K，默认 2.0
        column: 计算所用列名，默认 close

    Returns:
        包含 UPPER/MID/LOWER 三列的 DataFrame
    """
    _validate_dataframe(df, [column])
    series = _get_series(df, column)

    if period <= 0:
        raise ValueError(f"BOLL 周期必须为正整数，当前值: {period}")
    if std_dev <= 0:
        raise ValueError(f"标准差倍数必须为正数，当前值: {std_dev}")

    # 中轨: 简单移动平均
    mid = series.rolling(window=period, min_periods=1).mean()

    # 标准差: 使用总体标准差 (ddof=0)
    std = series.rolling(window=period, min_periods=1).std(ddof=0)

    # 上轨和下轨
    upper = mid + std_dev * std
    lower = mid - std_dev * std

    result = pd.DataFrame({
        "UPPER": upper,
        "MID": mid,
        "LOWER": lower,
    }, index=df.index)

    return result


# ============================================================
# KDJ - 随机指标
# ============================================================

def calculate_kdj(
    df: pd.DataFrame,
    n: int = 9,
    m1: int = 3,
    m2: int = 3
) -> pd.DataFrame:
    """
    计算 KDJ 随机指标

    - RSV = (CLOSE - LLV(LOW, N)) / (HHV(HIGH, N) - LLV(LOW, N)) * 100
    - K = SMA(RSV, M1, 1)    (通达信 SMA: K = (RSV*1 + 前K*(M1-1)) / M1)
    - D = SMA(K, M2, 1)      (通达信 SMA: D = (K*1 + 前D*(M2-1)) / M2)
    - J = 3 * K - 2 * D

    Args:
        df: 包含 OHLCV 数据的 DataFrame
        n: RSV 周期，默认 9
        m1: K 值平滑周期，默认 3
        m2: D 值平滑周期，默认 3

    Returns:
        包含 K/D/J 三列的 DataFrame
    """
    _validate_dataframe(df, ["high", "low", "close"])

    high = _get_series(df, "high")
    low = _get_series(df, "low")
    close = _get_series(df, "close")

    if n <= 0 or m1 <= 0 or m2 <= 0:
        raise ValueError("KDJ 所有周期参数必须为正整数")

    # 计算 N 日最高价和最低价
    high_n = high.rolling(window=n, min_periods=1).max()
    low_n = low.rolling(window=n, min_periods=1).min()

    # 计算 RSV，避免除零
    diff = high_n - low_n
    rsv = np.where(diff == 0, 50.0, (close - low_n) / diff * 100.0)
    rsv = pd.Series(rsv, index=df.index)

    # 计算 K 值（通达信 SMA 递推）
    k_values = np.zeros(len(rsv))
    k_values[0] = 50.0  # 初始值为 50
    for i in range(1, len(rsv)):
        k_values[i] = (rsv.iloc[i] * 1 + k_values[i - 1] * (m1 - 1)) / m1

    # 计算 D 值（通达信 SMA 递推）
    d_values = np.zeros(len(rsv))
    d_values[0] = 50.0  # 初始值为 50
    for i in range(1, len(k_values)):
        d_values[i] = (k_values[i] * 1 + d_values[i - 1] * (m2 - 1)) / m2

    # 计算 J 值
    j_values = 3 * k_values - 2 * d_values

    result = pd.DataFrame({
        "K": pd.Series(k_values, index=df.index),
        "D": pd.Series(d_values, index=df.index),
        "J": pd.Series(j_values, index=df.index),
    }, index=df.index)

    return result


# ============================================================
# VOL - 成交量均线
# ============================================================

def calculate_vol(
    df: pd.DataFrame,
    periods: list[int] | None = None
) -> pd.DataFrame:
    """
    计算成交量均线

    输出原始成交量及其多条移动平均线

    Args:
        df: 包含 OHLCV 数据的 DataFrame
        periods: 均线周期列表，默认 [5, 10, 20]

    Returns:
        包含 VOL/MAVOL5/MAVOL10/MAVOL20 等列的 DataFrame
    """
    _validate_dataframe(df, ["volume"])
    volume = _get_series(df, "volume")

    if periods is None:
        periods = [5, 10, 20]

    result_data = {"VOL": volume}

    for period in periods:
        if period <= 0:
            logger.warning(f"VOL 均线周期必须为正整数，跳过: {period}")
            continue
        ma_vol = volume.rolling(window=period, min_periods=1).mean()
        result_data[f"MAVOL{period}"] = ma_vol

    result = pd.DataFrame(result_data, index=df.index)
    return result


# ============================================================
# 指标引擎统一调度
# ============================================================

# 内置指标注册表：指标名 -> 计算函数
BUILTIN_INDICATORS = {
    "MA": calculate_ma,
    "EMA": calculate_ema,
    "SMA": calculate_sma,
    "MACD": calculate_macd,
    "RSI": calculate_rsi,
    "BOLL": calculate_boll,
    "KDJ": calculate_kdj,
    "VOL": calculate_vol,
}


def calculate_indicator(
    indicator_name: str,
    df: pd.DataFrame,
    parameters: dict | None = None
) -> pd.DataFrame | pd.Series:
    """
    指标计算统一入口

    根据指标名称调度对应的计算函数，支持传入自定义参数。

    Args:
        indicator_name: 指标名称（如 MA/EMA/MACD/RSI/BOLL/KDJ/VOL）
        df: 包含 OHLCV 数据的 DataFrame
        parameters: 指标参数字典，如 {"period": 20} 或 {"fast_period": 12, "slow_period": 26}

    Returns:
        计算结果 DataFrame 或 Series

    Raises:
        ValueError: 指标名称不存在或参数错误
    """
    indicator_name_upper = indicator_name.upper()

    if indicator_name_upper not in BUILTIN_INDICATORS:
        raise ValueError(
            f"不支持的内置指标: {indicator_name}，"
            f"支持的指标: {list(BUILTIN_INDICATORS.keys())}"
        )

    calc_func = BUILTIN_INDICATORS[indicator_name_upper]
    params = parameters or {}

    try:
        logger.info(f"计算指标: {indicator_name_upper}, 参数: {params}")
        result = calc_func(df, **params)
        logger.info(f"指标 {indicator_name_upper} 计算完成，数据行数: {len(result)}")
        return result
    except TypeError as e:
        raise ValueError(f"指标 {indicator_name_upper} 参数错误: {str(e)}") from e
    except Exception as e:
        logger.error(f"计算指标 {indicator_name_upper} 失败: {str(e)}")
        raise


def get_indicator_info() -> list[dict]:
    """
    获取所有内置指标的元信息

    Returns:
        指标信息列表，包含名称、描述、默认参数等
    """
    return [
        {
            "name": "MA",
            "display_name": "移动平均线",
            "category": "trend",
            "description": "简单移动平均线，用于判断趋势方向",
            "default_params": {"period": 20, "column": "close"},
            "output_type": "overlay",
        },
        {
            "name": "EMA",
            "display_name": "指数移动平均线",
            "category": "trend",
            "description": "指数加权移动平均线，对近期价格更敏感",
            "default_params": {"period": 20, "column": "close"},
            "output_type": "overlay",
        },
        {
            "name": "SMA",
            "display_name": "中国式移动平均",
            "category": "trend",
            "description": "通达信 SMA 函数，可自定义权重",
            "default_params": {"period": 20, "weight": 1, "column": "close"},
            "output_type": "overlay",
        },
        {
            "name": "MACD",
            "display_name": "指数平滑异同移动平均线",
            "category": "trend",
            "description": "由 DIF/DEA/MACD 柱组成，判断趋势强弱和转折",
            "default_params": {"fast_period": 12, "slow_period": 26, "signal_period": 9},
            "output_type": "separate",
        },
        {
            "name": "RSI",
            "display_name": "相对强弱指标",
            "category": "swing",
            "description": "衡量价格变动的速度和变化，判断超买超卖",
            "default_params": {"period": 14},
            "output_type": "separate",
        },
        {
            "name": "BOLL",
            "display_name": "布林带",
            "category": "trend",
            "description": "由上轨/中轨/下轨组成，判断价格波动范围",
            "default_params": {"period": 20, "std_dev": 2.0},
            "output_type": "overlay",
        },
        {
            "name": "KDJ",
            "display_name": "随机指标",
            "category": "swing",
            "description": "由 K/D/J 三线组成，判断超买超卖和趋势转折",
            "default_params": {"n": 9, "m1": 3, "m2": 3},
            "output_type": "separate",
        },
        {
            "name": "VOL",
            "display_name": "成交量均线",
            "category": "volume",
            "description": "成交量柱状图及均线",
            "default_params": {"periods": [5, 10, 20]},
            "output_type": "separate",
        },
    ]
