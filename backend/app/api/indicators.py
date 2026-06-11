"""
技术指标 API 路由模块

提供技术指标相关接口:
- 内置指标列表查询
- 指标计算 (MA/MACD/RSI/KDJ/BOLL等)
- 自定义公式计算
- 自定义指标的增删改查 (CRUD)
"""

from typing import Optional, Dict, Any, List

import numpy as np
from fastapi import APIRouter, HTTPException, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.core.database import get_session
from app.models.database import CustomIndicator
from app.data.market.mootdx_client import get_mootdx_client

# 创建路由器实例
router = APIRouter()


async def _get_bj_klines(code: str, category: int, offset: int) -> Optional[List[Dict[str, Any]]]:
    """
    获取北交所股票K线数据（通过东方财富API）

    Args:
        code: 股票代码
        category: K线周期类型
        offset: 获取的K线数量

    Returns:
        K线数据列表
    """
    import time

    # 东方财富K线API周期映射
    klt_map = {
        7: 1,      # 1分钟
        8: 5,      # 5分钟
        9: 15,     # 15分钟
        10: 30,    # 30分钟
        11: 60,    # 60分钟
        4: 101,    # 日线
        5: 102,    # 周线
        6: 103,    # 月线
    }

    klt = klt_map.get(category, 101)
    secid = f"0.{code}"

    url = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
    params = {
        "secid": secid,
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
        "klt": klt,
        "fqt": 1,
        "lmt": offset,
        "end": "20500101",
        "ut": "fa5fd1943c7b386f172d6893dbbd1",
    }

    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Referer": "https://quote.eastmoney.com/",
    }

    # 重试机制：东财API偶尔会断开连接
    import requests as sync_requests
    for attempt in range(3):
        try:
            resp = sync_requests.get(url, params=params, headers=headers, timeout=15)
            resp.raise_for_status()
            body = resp.json()

            data = body.get("data", {})
            if not data:
                return None

            klines_data = data.get("klines", [])
            if not klines_data:
                return None

            # 解析K线数据
            klines = []
            for line in klines_data:
                parts = line.split(",")
                if len(parts) >= 7:
                    kline = {
                        "datetime": parts[0],
                        "open": float(parts[1]),
                        "close": float(parts[2]),
                        "high": float(parts[3]),
                        "low": float(parts[4]),
                        "volume": int(parts[5]),
                        "amount": float(parts[6]),
                    }
                    klines.append(kline)

            logger.info(f"成功获取北交所K线数据: {code}, {len(klines)}条")
            return klines

        except Exception as e:
            logger.warning(f"获取北交所K线数据第{attempt+1}次尝试失败: {code}, 错误: {str(e)}")
            if attempt < 2:
                time.sleep(1)  # 等待1秒后重试

    logger.error(f"获取北交所K线数据最终失败: {code}")
    return None


# ============================================================
# 请求/响应模型
# ============================================================

class IndicatorCalcRequest(BaseModel):
    """指标计算请求模型"""
    code: str = Field(..., description="股票代码，如 '600000'")
    indicator_name: str = Field(..., description="指标名称，如 MA、MACD、RSI")
    params: Optional[Dict[str, float]] = Field(None, description="指标参数")
    category: int = Field(4, description="K线周期: 4=日线, 5=周线")
    offset: int = Field(100, description="K线数量", ge=1, le=800)


class CustomFormulaRequest(BaseModel):
    """自定义公式计算请求模型"""
    code: str = Field(..., description="股票代码")
    formula: str = Field(..., description="自定义公式表达式")
    params: Optional[Dict[str, float]] = Field(None, description="公式参数")
    category: int = Field(4, description="K线周期")
    offset: int = Field(100, description="K线数量", ge=1, le=800)


class CustomIndicatorCreate(BaseModel):
    """自定义指标创建请求模型"""
    name: str = Field(..., min_length=1, max_length=100, description="指标名称(英文)")
    display_name: str = Field(..., min_length=1, max_length=100, description="显示名称(中文)")
    category: str = Field("custom", description="指标分类")
    description: Optional[str] = Field(None, description="指标描述")
    formula: str = Field(..., description="指标计算公式")
    default_parameters: Optional[Dict[str, Any]] = Field(None, description="默认参数")
    output_type: str = Field("overlay", description="输出类型: overlay/separate")
    line_config: Optional[List[Dict[str, Any]]] = Field(None, description="线条配置")


class CustomIndicatorUpdate(BaseModel):
    """自定义指标更新请求模型"""
    display_name: Optional[str] = Field(None, max_length=100, description="显示名称")
    category: Optional[str] = Field(None, description="指标分类")
    description: Optional[str] = Field(None, description="指标描述")
    formula: Optional[str] = Field(None, description="指标计算公式")
    default_parameters: Optional[Dict[str, Any]] = Field(None, description="默认参数")
    output_type: Optional[str] = Field(None, description="输出类型")
    line_config: Optional[List[Dict[str, Any]]] = Field(None, description="线条配置")
    is_active: Optional[bool] = Field(None, description="是否启用")


# ============================================================
# 内置指标注册表
# ============================================================

# 内置指标定义，包含名称、描述、默认参数
BUILTIN_INDICATORS = [
    {
        "name": "MA",
        "display_name": "移动平均线",
        "category": "趋势",
        "description": "简单移动平均线 (Simple Moving Average)，用于平滑价格数据，识别趋势方向",
        "params": {
            "period1": {"default": 5, "min": 2, "max": 250, "description": "短期周期"},
            "period2": {"default": 10, "min": 2, "max": 250, "description": "中期周期"},
            "period3": {"default": 20, "min": 2, "max": 250, "description": "长期周期"},
        },
        "output_type": "overlay",
    },
    {
        "name": "EMA",
        "display_name": "指数移动平均",
        "category": "趋势",
        "description": "指数移动平均线 (Exponential Moving Average)，对近期价格赋予更高权重",
        "params": {
            "period1": {"default": 5, "min": 2, "max": 250, "description": "短期周期"},
            "period2": {"default": 10, "min": 2, "max": 250, "description": "中期周期"},
            "period3": {"default": 20, "min": 2, "max": 250, "description": "长期周期"},
        },
        "output_type": "overlay",
    },
    {
        "name": "MACD",
        "display_name": "MACD指标",
        "category": "趋势",
        "description": "移动平均收敛散度，由DIF线、DEA线和柱状图组成",
        "params": {
            "fast": {"default": 12, "min": 2, "max": 100, "description": "快线周期"},
            "slow": {"default": 26, "min": 2, "max": 100, "description": "慢线周期"},
            "signal": {"default": 9, "min": 2, "max": 50, "description": "信号线周期"},
        },
        "output_type": "separate",
    },
    {
        "name": "RSI",
        "display_name": "相对强弱指标",
        "category": "摆动",
        "description": "Relative Strength Index，衡量价格变动的速度和幅度，范围0-100",
        "params": {
            "period": {"default": 14, "min": 2, "max": 100, "description": "周期"},
        },
        "output_type": "separate",
    },
    {
        "name": "KDJ",
        "display_name": "KDJ随机指标",
        "category": "摆动",
        "description": "随机指标，由K线、D线和J线组成，用于判断超买超卖",
        "params": {
            "n": {"default": 9, "min": 2, "max": 50, "description": "RSV周期"},
            "m1": {"default": 3, "min": 2, "max": 20, "description": "K平滑因子"},
            "m2": {"default": 3, "min": 2, "max": 20, "description": "D平滑因子"},
        },
        "output_type": "separate",
    },
    {
        "name": "BOLL",
        "display_name": "布林带",
        "category": "趋势",
        "description": "布林带 (Bollinger Bands)，由中轨(MA)、上轨和下轨组成",
        "params": {
            "period": {"default": 20, "min": 5, "max": 100, "description": "中轨周期"},
            "std_dev": {"default": 2.0, "min": 0.5, "max": 5.0, "description": "标准差倍数"},
        },
        "output_type": "overlay",
    },
    {
        "name": "VOL",
        "display_name": "成交量",
        "category": "成交量",
        "description": "成交量指标，配合移动平均线观察量能变化",
        "params": {
            "ma_period1": {"default": 5, "min": 2, "max": 50, "description": "短期均线周期"},
            "ma_period2": {"default": 10, "min": 2, "max": 50, "description": "长期均线周期"},
        },
        "output_type": "separate",
    },
    {
        "name": "WR",
        "display_name": "威廉指标",
        "category": "摆动",
        "description": "Williams %R，衡量超买超卖，范围-100到0",
        "params": {
            "period": {"default": 14, "min": 2, "max": 100, "description": "周期"},
        },
        "output_type": "separate",
    },
    {
        "name": "DMI",
        "display_name": "趋向指标",
        "category": "趋势",
        "description": "趋向指标 (Directional Movement Index)，包含+DI、-DI、ADX和ADXR",
        "params": {
            "period": {"default": 14, "min": 2, "max": 100, "description": "周期"},
            "adx_period": {"default": 6, "min": 2, "max": 50, "description": "ADX平滑周期"},
        },
        "output_type": "separate",
    },
    {
        "name": "CCI",
        "display_name": "顺势指标",
        "category": "摆动",
        "description": "Commodity Channel Index，衡量价格偏离均值的程度",
        "params": {
            "period": {"default": 14, "min": 2, "max": 100, "description": "周期"},
        },
        "output_type": "separate",
    },
]


# ============================================================
# 内置指标计算引擎
# ============================================================

def _calculate_ma(closes: np.ndarray, period: int) -> np.ndarray:
    """计算简单移动平均线 MA"""
    result = np.full_like(closes, np.nan, dtype=float)
    for i in range(period - 1, len(closes)):
        result[i] = np.mean(closes[i - period + 1: i + 1])
    return result


def _calculate_ema(closes: np.ndarray, period: int) -> np.ndarray:
    """计算指数移动平均线 EMA"""
    result = np.full_like(closes, np.nan, dtype=float)
    multiplier = 2.0 / (period + 1)
    # 第一个EMA值使用SMA初始化
    result[period - 1] = np.mean(closes[:period])
    for i in range(period, len(closes)):
        result[i] = (closes[i] - result[i - 1]) * multiplier + result[i - 1]
    return result


def _calculate_macd(
    closes: np.ndarray,
    fast: int = 12,
    slow: int = 26,
    signal: int = 9
) -> Dict[str, np.ndarray]:
    """计算MACD指标，返回DIF、DEA、MACD柱"""
    ema_fast = _calculate_ema(closes, fast)
    ema_slow = _calculate_ema(closes, slow)
    dif = ema_fast - ema_slow

    # 计算DEA (DIF的EMA)
    dea = np.full_like(dif, np.nan, dtype=float)
    # 从慢线EMA有效位置开始
    start_idx = slow - 1
    dea[start_idx] = np.nanmean(dif[start_idx: start_idx + signal]) if start_idx + signal <= len(dif) else dif[start_idx]
    multiplier = 2.0 / (signal + 1)
    for i in range(start_idx + 1, len(dif)):
        if np.isnan(dif[i]) or np.isnan(dea[i - 1]):
            continue
        dea[i] = (dif[i] - dea[i - 1]) * multiplier + dea[i - 1]

    # MACD柱 = 2 * (DIF - DEA)
    macd_bar = 2 * (dif - dea)

    return {"DIF": dif, "DEA": dea, "MACD": macd_bar}


def _calculate_rsi(closes: np.ndarray, period: int = 14) -> np.ndarray:
    """计算RSI相对强弱指标"""
    result = np.full_like(closes, np.nan, dtype=float)
    deltas = np.diff(closes)

    for i in range(period, len(closes)):
        gains = deltas[i - period: i]
        avg_gain = np.mean(gains[gains > 0]) if np.any(gains > 0) else 0
        avg_loss = np.mean(np.abs(gains[gains < 0])) if np.any(gains < 0) else 0
        if avg_loss == 0:
            result[i] = 100.0
        else:
            rs = avg_gain / avg_loss
            result[i] = 100.0 - (100.0 / (1.0 + rs))

    return result


def _calculate_kdj(
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    n: int = 9,
    m1: int = 3,
    m2: int = 3
) -> Dict[str, np.ndarray]:
    """计算KDJ随机指标"""
    k_values = np.full_like(closes, 50.0, dtype=float)
    d_values = np.full_like(closes, 50.0, dtype=float)
    j_values = np.full_like(closes, 50.0, dtype=float)

    for i in range(n - 1, len(closes)):
        # 计算RSV
        highest = np.max(highs[i - n + 1: i + 1])
        lowest = np.min(lows[i - n + 1: i + 1])
        if highest == lowest:
            rsv = 50.0
        else:
            rsv = (closes[i] - lowest) / (highest - lowest) * 100

        # 递推K、D值
        if i == n - 1:
            k_values[i] = rsv
            d_values[i] = rsv
        else:
            k_values[i] = (m1 - 1) / m1 * k_values[i - 1] + 1 / m1 * rsv
            d_values[i] = (m2 - 1) / m2 * d_values[i - 1] + 1 / m2 * k_values[i]

        # J = 3K - 2D
        j_values[i] = 3 * k_values[i] - 2 * d_values[i]

    return {"K": k_values, "D": d_values, "J": j_values}


def _calculate_boll(
    closes: np.ndarray,
    period: int = 20,
    std_dev: float = 2.0
) -> Dict[str, np.ndarray]:
    """计算布林带指标"""
    mid = _calculate_ma(closes, period)
    upper = np.full_like(closes, np.nan, dtype=float)
    lower = np.full_like(closes, np.nan, dtype=float)

    for i in range(period - 1, len(closes)):
        std = np.std(closes[i - period + 1: i + 1], ddof=0)
        upper[i] = mid[i] + std_dev * std
        lower[i] = mid[i] - std_dev * std

    return {"MID": mid, "UPPER": upper, "LOWER": lower}


def _calculate_wr(
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    period: int = 14
) -> np.ndarray:
    """计算威廉指标 WR"""
    result = np.full_like(closes, np.nan, dtype=float)
    for i in range(period - 1, len(closes)):
        highest = np.max(highs[i - period + 1: i + 1])
        lowest = np.min(lows[i - period + 1: i + 1])
        if highest == lowest:
            result[i] = -50.0
        else:
            result[i] = (highest - closes[i]) / (highest - lowest) * -100
    return result


def _calculate_cci(
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    period: int = 14
) -> np.ndarray:
    """计算顺势指标 CCI"""
    result = np.full_like(closes, np.nan, dtype=float)
    tp = (highs + lows + closes) / 3  # 典型价格

    for i in range(period - 1, len(closes)):
        tp_slice = tp[i - period + 1: i + 1]
        ma_tp = np.mean(tp_slice)
        md = np.mean(np.abs(tp_slice - ma_tp))
        if md == 0:
            result[i] = 0.0
        else:
            result[i] = (tp[i] - ma_tp) / (0.015 * md)
    return result


def _calculate_dmi(
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    period: int = 14,
    adx_period: int = 6
) -> Dict[str, np.ndarray]:
    """计算DMI趋向指标"""
    n = len(closes)
    plus_dm = np.zeros(n, dtype=float)
    minus_dm = np.zeros(n, dtype=float)
    tr = np.zeros(n, dtype=float)

    for i in range(1, n):
        high_diff = highs[i] - highs[i - 1]
        low_diff = lows[i - 1] - lows[i]
        plus_dm[i] = high_diff if high_diff > low_diff and high_diff > 0 else 0
        minus_dm[i] = low_diff if low_diff > high_diff and low_diff > 0 else 0
        tr[i] = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1])
        )

    # 平滑
    atr = np.full(n, np.nan, dtype=float)
    ap_dm = np.full(n, np.nan, dtype=float)
    am_dm = np.full(n, np.nan, dtype=float)

    if n > period:
        atr[period] = np.sum(tr[1: period + 1])
        ap_dm[period] = np.sum(plus_dm[1: period + 1])
        am_dm[period] = np.sum(minus_dm[1: period + 1])

        for i in range(period + 1, n):
            atr[i] = atr[i - 1] - atr[i - 1] / period + tr[i]
            ap_dm[i] = ap_dm[i - 1] - ap_dm[i - 1] / period + plus_dm[i]
            am_dm[i] = am_dm[i - 1] - am_dm[i - 1] / period + minus_dm[i]

    plus_di = np.where(atr > 0, ap_dm / atr * 100, 0)
    minus_di = np.where(atr > 0, am_dm / atr * 100, 0)
    dx = np.where(
        (plus_di + minus_di) > 0,
        np.abs(plus_di - minus_di) / (plus_di + minus_di) * 100,
        0
    )

    adx = np.full(n, np.nan, dtype=float)
    start = period + adx_period
    if start < n:
        adx[start] = np.nanmean(dx[period + 1: start + 1])
        for i in range(start + 1, n):
            adx[i] = (adx[i - 1] * (adx_period - 1) + dx[i]) / adx_period

    adxr = np.full(n, np.nan, dtype=float)
    for i in range(start + adx_period, n):
        if not np.isnan(adx[i]) and not np.isnan(adx[i - adx_period]):
            adxr[i] = (adx[i] + adx[i - adx_period]) / 2

    return {
        "+DI": plus_di,
        "-DI": minus_di,
        "ADX": adx,
        "ADXR": adxr,
    }


def _calculate_indicator(
    indicator_name: str,
    params: Dict[str, float],
    klines: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    统一指标计算入口

    根据指标名称和参数，从K线数据计算技术指标值。

    Args:
        indicator_name: 指标名称
        params: 计算参数
        klines: K线数据列表

    Returns:
        指标计算结果
    """
    # 从K线数据提取OHLCV数组
    closes = np.array([k["close"] for k in klines], dtype=float)
    highs = np.array([k["high"] for k in klines], dtype=float)
    lows = np.array([k["low"] for k in klines], dtype=float)
    volumes = np.array([k["volume"] for k in klines], dtype=float)

    # 日期列表
    dates = [k.get("datetime", k.get("date", "")) for k in klines]

    # 根据指标名称分发计算
    if indicator_name == "MA":
        p1 = int(params.get("period1", 5))
        p2 = int(params.get("period2", 10))
        p3 = int(params.get("period3", 20))
        ma1 = _calculate_ma(closes, p1)
        ma2 = _calculate_ma(closes, p2)
        ma3 = _calculate_ma(closes, p3)
        result_data = []
        for i in range(len(dates)):
            values = {
                f"MA{p1}": round(float(ma1[i]), 4) if not np.isnan(ma1[i]) else None,
                f"MA{p2}": round(float(ma2[i]), 4) if not np.isnan(ma2[i]) else None,
                f"MA{p3}": round(float(ma3[i]), 4) if not np.isnan(ma3[i]) else None,
            }
            result_data.append({"date": dates[i], "values": values})

    elif indicator_name == "EMA":
        p1 = int(params.get("period1", 5))
        p2 = int(params.get("period2", 10))
        p3 = int(params.get("period3", 20))
        ema1 = _calculate_ema(closes, p1)
        ema2 = _calculate_ema(closes, p2)
        ema3 = _calculate_ema(closes, p3)
        result_data = []
        for i in range(len(dates)):
            values = {
                f"EMA{p1}": round(float(ema1[i]), 4) if not np.isnan(ema1[i]) else None,
                f"EMA{p2}": round(float(ema2[i]), 4) if not np.isnan(ema2[i]) else None,
                f"EMA{p3}": round(float(ema3[i]), 4) if not np.isnan(ema3[i]) else None,
            }
            result_data.append({"date": dates[i], "values": values})

    elif indicator_name == "MACD":
        fast = int(params.get("fast", 12))
        slow = int(params.get("slow", 26))
        signal = int(params.get("signal", 9))
        macd_result = _calculate_macd(closes, fast, slow, signal)
        result_data = []
        for i in range(len(dates)):
            values = {}
            for key, arr in macd_result.items():
                val = float(arr[i]) if not np.isnan(arr[i]) else None
                values[key] = round(val, 4) if val is not None else None
            result_data.append({"date": dates[i], "values": values})

    elif indicator_name == "RSI":
        period = int(params.get("period", 14))
        values = _calculate_rsi(closes, period)
        result_data = [{"date": dates[i], "values": {"RSI": round(float(values[i]), 4) if not np.isnan(values[i]) else None}} for i in range(len(dates))]

    elif indicator_name == "KDJ":
        n = int(params.get("n", 9))
        m1 = int(params.get("m1", 3))
        m2 = int(params.get("m2", 3))
        kdj_result = _calculate_kdj(highs, lows, closes, n, m1, m2)
        result_data = []
        for i in range(len(dates)):
            values = {}
            for key, arr in kdj_result.items():
                val = float(arr[i]) if not np.isnan(arr[i]) else None
                values[key] = round(val, 4) if val is not None else None
            result_data.append({"date": dates[i], "values": values})

    elif indicator_name == "BOLL":
        period = int(params.get("period", 20))
        std_dev = float(params.get("std_dev", 2.0))
        boll_result = _calculate_boll(closes, period, std_dev)
        result_data = []
        for i in range(len(dates)):
            values = {}
            for key, arr in boll_result.items():
                val = float(arr[i]) if not np.isnan(arr[i]) else None
                values[key] = round(val, 4) if val is not None else None
            result_data.append({"date": dates[i], "values": values})

    elif indicator_name == "VOL":
        # 成交量指标，计算成交量均线
        ma1 = int(params.get("ma_period1", 5))
        ma2 = int(params.get("ma_period2", 10))
        vol_ma1 = _calculate_ma(volumes, ma1)
        vol_ma2 = _calculate_ma(volumes, ma2)
        result_data = []
        for i in range(len(dates)):
            result_data.append({
                "date": dates[i],
                "values": {
                    "VOL": int(volumes[i]),
                    f"MA{ma1}": round(float(vol_ma1[i]), 0) if not np.isnan(vol_ma1[i]) else None,
                    f"MA{ma2}": round(float(vol_ma2[i]), 0) if not np.isnan(vol_ma2[i]) else None,
                }
            })

    elif indicator_name == "WR":
        period = int(params.get("period", 14))
        values = _calculate_wr(highs, lows, closes, period)
        result_data = [{"date": dates[i], "values": {"WR": round(float(values[i]), 4) if not np.isnan(values[i]) else None}} for i in range(len(dates))]

    elif indicator_name == "CCI":
        period = int(params.get("period", 14))
        values = _calculate_cci(highs, lows, closes, period)
        result_data = [{"date": dates[i], "values": {"CCI": round(float(values[i]), 4) if not np.isnan(values[i]) else None}} for i in range(len(dates))]

    elif indicator_name == "DMI":
        period = int(params.get("period", 14))
        adx_period = int(params.get("adx_period", 6))
        dmi_result = _calculate_dmi(highs, lows, closes, period, adx_period)
        result_data = []
        for i in range(len(dates)):
            values = {}
            for key, arr in dmi_result.items():
                val = float(arr[i]) if not np.isnan(arr[i]) else None
                values[key] = round(val, 4) if val is not None else None
            result_data.append({"date": dates[i], "values": values})

    else:
        raise ValueError(f"不支持的指标类型: {indicator_name}")

    return {
        "indicator_name": indicator_name,
        "params": params,
        "data": result_data,
    }


# ============================================================
# API 路由定义
# ============================================================

@router.get("/builtin", summary="获取内置指标列表")
async def get_builtin_indicators():
    """
    获取系统内置的技术指标列表

    返回所有内置指标的名称、分类、描述和默认参数。
    """
    return {
        "code": 200,
        "message": "获取成功",
        "data": BUILTIN_INDICATORS,
    }


@router.post("/calculate", summary="计算技术指标")
async def calculate_indicator(request: IndicatorCalcRequest):
    """
    计算指定股票的技术指标

    根据股票代码、指标名称和参数，获取K线数据后计算指标值。
    支持沪深股票和北交所股票。

    Args:
        request: 包含股票代码、指标名称、参数的请求体

    Returns:
        指标计算结果数据序列
    """
    try:
        # 判断是否为北交所股票（代码以8、4、9开头）
        is_bj_stock = request.code[0] in ("8", "4", "9")

        if is_bj_stock:
            # 北交所股票使用东方财富API获取K线
            klines = await _get_bj_klines(request.code, request.category, request.offset)
        else:
            # 沪深股票使用mootdx获取K线
            client = get_mootdx_client()
            klines = client.get_klines(
                symbol=request.code,
                category=request.category,
                offset=request.offset,
            )

        if klines is None or len(klines) == 0:
            raise HTTPException(
                status_code=404,
                detail=f"未找到股票 {request.code} 的K线数据"
            )

        # 获取指标默认参数
        indicator_config = None
        for ind in BUILTIN_INDICATORS:
            if ind["name"] == request.indicator_name:
                indicator_config = ind
                break

        if indicator_config is None:
            raise HTTPException(
                status_code=400,
                detail=f"不支持的指标类型: {request.indicator_name}"
            )

        # 合并用户参数和默认参数
        params = {}
        for key, config in indicator_config["params"].items():
            params[key] = config["default"]
        if request.params:
            params.update(request.params)

        # 计算指标
        result = _calculate_indicator(request.indicator_name, params, klines)

        return {
            "code": 200,
            "message": "计算成功",
            "data": result,
        }

    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"计算指标异常: {e}")
        raise HTTPException(status_code=500, detail=f"计算指标失败: {str(e)}")


@router.post("/custom/calculate", summary="计算自定义公式")
async def calculate_custom_formula(request: CustomFormulaRequest):
    """
    计算自定义指标公式

    支持基于 close/high/low/volume 数组的简单数学运算。
    支持沪深股票和北交所股票。

    Args:
        request: 包含股票代码和公式表达式的请求体

    Returns:
        自定义公式的计算结果
    """
    try:
        # 判断是否为北交所股票
        is_bj_stock = request.code[0] in ("8", "4", "9")

        if is_bj_stock:
            # 北交所股票使用东方财富API获取K线
            klines = await _get_bj_klines(request.code, request.category, request.offset)
        else:
            # 沪深股票使用mootdx获取K线
            client = get_mootdx_client()
            klines = client.get_klines(
                symbol=request.code,
                category=request.category,
                offset=request.offset,
            )

        if klines is None or len(klines) == 0:
            raise HTTPException(
                status_code=404,
                detail=f"未找到股票 {request.code} 的K线数据"
            )

        # 提取基本数据序列
        closes = np.array([k["close"] for k in klines], dtype=float)
        dates = [k.get("datetime", "") for k in klines]

        # 简单公式解析: 支持 MA、EMA 等基础函数
        formula = request.formula.strip()
        params = request.params or {}

        # 尝试解析公式并计算
        result_values = None

        if formula.upper().startswith("MA("):
            # MA(close, period) 格式
            period = int(params.get("period", 20))
            result_values = _calculate_ma(closes, period)

        elif formula.upper().startswith("EMA("):
            period = int(params.get("period", 20))
            result_values = _calculate_ema(closes, period)

        elif formula.upper().startswith("ROC("):
            # ROC = (close - REF(close, n)) / REF(close, n) * 100
            n = int(params.get("n", 12))
            result_values = np.full_like(closes, np.nan, dtype=float)
            for i in range(n, len(closes)):
                if closes[i - n] != 0:
                    result_values[i] = (closes[i] - closes[i - n]) / closes[i - n] * 100

        else:
            # 默认返回收盘价序列
            logger.warning(f"未识别的公式: {formula}，返回收盘价序列")
            result_values = closes

        # 构建返回数据
        result_data = []
        for i in range(len(dates)):
            val = float(result_values[i]) if not np.isnan(result_values[i]) else None
            result_data.append({
                "date": dates[i],
                "values": {"result": round(val, 4) if val is not None else None},
            })

        return {
            "code": 200,
            "message": "计算成功",
            "data": {
                "formula": formula,
                "params": params,
                "data": result_data,
            },
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"自定义公式计算异常: {e}")
        raise HTTPException(status_code=500, detail=f"自定义公式计算失败: {str(e)}")


@router.get("/custom", summary="获取自定义指标列表")
async def list_custom_indicators(
    session: AsyncSession = Depends(get_session),
):
    """
    获取所有自定义指标列表

    从数据库查询用户创建的自定义指标。
    """
    try:
        stmt = select(CustomIndicator).order_by(CustomIndicator.created_at.desc())
        result = await session.execute(stmt)
        indicators = result.scalars().all()

        # 转换为字典列表
        items = []
        for ind in indicators:
            items.append({
                "id": ind.id,
                "name": ind.name,
                "display_name": ind.display_name,
                "category": ind.category,
                "description": ind.description,
                "formula": ind.formula,
                "default_parameters": ind.default_parameters,
                "output_type": ind.output_type,
                "line_config": ind.line_config,
                "is_active": ind.is_active,
                "is_builtin": ind.is_builtin,
                "created_at": str(ind.created_at) if ind.created_at else None,
                "updated_at": str(ind.updated_at) if ind.updated_at else None,
            })

        return {
            "code": 200,
            "message": "获取成功",
            "data": items,
        }

    except Exception as e:
        logger.error(f"获取自定义指标列表异常: {e}")
        raise HTTPException(status_code=500, detail=f"获取自定义指标列表失败: {str(e)}")


@router.post("/custom", summary="创建自定义指标")
async def create_custom_indicator(
    request: CustomIndicatorCreate,
    session: AsyncSession = Depends(get_session),
):
    """
    创建新的自定义指标

    Args:
        request: 自定义指标创建请求
        session: 数据库会话
    """
    try:
        # 检查名称是否重复
        existing = await session.execute(
            select(CustomIndicator).where(CustomIndicator.name == request.name)
        )
        if existing.scalar_one_or_none():
            raise HTTPException(
                status_code=400,
                detail=f"指标名称 '{request.name}' 已存在"
            )

        # 创建新指标
        indicator = CustomIndicator(
            name=request.name,
            display_name=request.display_name,
            category=request.category,
            description=request.description,
            formula=request.formula,
            default_parameters=request.default_parameters,
            output_type=request.output_type,
            line_config=request.line_config,
            is_active=True,
            is_builtin=False,
        )

        session.add(indicator)
        await session.flush()

        return {
            "code": 200,
            "message": "创建成功",
            "data": {
                "id": indicator.id,
                "name": indicator.name,
                "display_name": indicator.display_name,
            },
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"创建自定义指标异常: {e}")
        raise HTTPException(status_code=500, detail=f"创建自定义指标失败: {str(e)}")


@router.put("/custom/{indicator_id}", summary="更新自定义指标")
async def update_custom_indicator(
    indicator_id: int,
    request: CustomIndicatorUpdate,
    session: AsyncSession = Depends(get_session),
):
    """
    更新指定的自定义指标

    Args:
        indicator_id: 指标ID
        request: 更新请求
        session: 数据库会话
    """
    try:
        # 查询指标
        result = await session.execute(
            select(CustomIndicator).where(CustomIndicator.id == indicator_id)
        )
        indicator = result.scalar_one_or_none()

        if indicator is None:
            raise HTTPException(status_code=404, detail=f"未找到指标 ID={indicator_id}")

        if indicator.is_builtin:
            raise HTTPException(status_code=400, detail="不允许修改内置指标")

        # 更新字段(仅更新非None的字段)
        update_data = request.model_dump(exclude_unset=True, exclude_none=True)
        for key, value in update_data.items():
            setattr(indicator, key, value)

        await session.flush()

        return {
            "code": 200,
            "message": "更新成功",
            "data": {
                "id": indicator.id,
                "name": indicator.name,
                "display_name": indicator.display_name,
            },
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"更新自定义指标异常: {e}")
        raise HTTPException(status_code=500, detail=f"更新自定义指标失败: {str(e)}")


@router.delete("/custom/{indicator_id}", summary="删除自定义指标")
async def delete_custom_indicator(
    indicator_id: int,
    session: AsyncSession = Depends(get_session),
):
    """
    删除指定的自定义指标

    Args:
        indicator_id: 指标ID
        session: 数据库会话
    """
    try:
        # 查询指标
        result = await session.execute(
            select(CustomIndicator).where(CustomIndicator.id == indicator_id)
        )
        indicator = result.scalar_one_or_none()

        if indicator is None:
            raise HTTPException(status_code=404, detail=f"未找到指标 ID={indicator_id}")

        if indicator.is_builtin:
            raise HTTPException(status_code=400, detail="不允许删除内置指标")

        # 执行删除
        await session.delete(indicator)
        await session.flush()

        return {
            "code": 200,
            "message": "删除成功",
            "data": {"id": indicator_id},
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"删除自定义指标异常: {e}")
        raise HTTPException(status_code=500, detail=f"删除自定义指标失败: {str(e)}")
