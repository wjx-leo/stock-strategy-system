#!/usr/bin/env python3
"""
双池融合雷达 + 三轮冷血筛选 ETF 选股策略
===========================================
策略来源：视频教程选股策略

流水线：
  第1步 ─ 双池构建：静态核心池(130+只宽基/行业ETF) ∪ 动态流动性池(全市场日均成交额>5000万前100)
  第2步 ─ 趋势确认：收盘价>MA20 且 MA20>MA60（双均线过滤）
  第3步 ─ R²动量评分：25日年化收益率 × R²（奖励稳步上行，惩罚过山车）
  第4步 ─ 成交量排雷：当日量>5日均值2.5倍 → 剔除
  第5步 ─ 综合评分输出

数据源优先级：腾讯K线(不封IP) → mootdx(通达信) → 新浪
ETF列表来源：东方财富 push2 API（全市场ETF清单）

使用方式：
  python scripts/etf_dual_pool_radar.py [--output-csv /path/to/result.csv] [--top-n 20]
"""

import sys
import time
import json
import random
import math
import argparse
import urllib.request
import requests
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from scipy import stats as sp_stats

# ─── 配置 ────────────────────────────────────────────────────────────────
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
TODAY = datetime.now().strftime("%Y-%m-%d")

# ─── 静态核心池（130+只宽基及行业ETF）─────────────────────────────────────
# 覆盖：宽基指数、科技/医药/消费/SZ50 沪深300/中证500/创业板/科创板、行业主题
STATIC_POOL = {
    # === 宽基指数 ===
    "510050", "510300", "510500", "510880", "510900",  # 上证50/沪深300/中证500/红利/恒生
    "510310", "510330", "510350", "510580",             # 沪深300/中证500 增强
    "159919", "159922",                                  # 沪深300/中证500
    "588000", "588050", "588080", "588180", "588380",   # 科创50/科创100
    "159845", "159949", "159915", "159952", "159977",   # 中证1000/创业板50/创业板/创成长
    "512100", "515800", "516100",                        # 中证1000/800/智能制造
    "512090", "512220",                                  # 科技龙头/信息科技
    # === 港股/跨境 ===
    "159920", "510900", "513050", "513130", "513100",   # 恒生/恒生互联/中概互联/恒生科技/纳指
    "513180", "513330", "159941", "159605", "513500",   # 恒生科技/恒生互联/纳指/中概互联/标普500
    "513520", "159632", "159659", "159660",             # 日经/东南亚/亚太精选/亚洲龙头
    "164906",                                           # 中概互联(LOF)
    # === 券商/金融 ===
    "512880", "512000", "159993", "510230", "512800",   # 证券/券商ETF/金融科技/金融/银行
    "512700", "159825",                                  # 银行/保险
    # === 科技/半导体/芯片 ===
    "512760", "512480", "159995", "515050", "515230",   # 半导体/芯片/5G/人工智能/软件
    "159865", "159819", "515030", "515070", "159967",   # 稀土/人工智能/AI/云计算/最强科技
    "159997", "159813", "159766", "159857",             # 电子/半导体/光伏/光伏
    # === 新能源/汽车 ===
    "515790", "159755", "516160", "159840", "515980",   # 新能源/电池/新能源车/锂电池/科创新能源
    "159806", "159930", "159928",                        # 新能源/新能源车/新能源车
    # === 医药/医疗/生物 ===
    "512010", "159992", "159828", "159938", "512170",   # 医药ETF/创新药/医疗/医药卫生/医疗
    "159841", "159859", "516820", "512290", "159883",   # 生物医药/生物科技/创新药/生物医药/医疗器械
    # === 消费 ===
    "159928", "510150", "159874", "515170", "159936",   # 消费/消费80/消费龙头/食品饮料/消费龙头
    "512690", "515650",                                  # 酒ETF/消费50
    # === 军工/国防 ===
    "512660", "512710", "159755", "159865",              # 军工ETF/军工龙头/国防军工
    # === 有色/煤炭/资源 ===
    "159876", "512400", "510170", "515220",              # 有色/有色金属/商品/煤炭
    # === 地产/基建 ===
    "512200", "159609", "516970", "159806",              # 房地产/建材/基建
    # === 农业/养殖 ===
    "159825", "159827", "516970",                        # 养殖ETF/农业ETF
    # === 通信/传媒 ===
    "515880", "512980", "159905", "159869",              # 通信ETF/传媒ETF/深100/游戏ETF
    # === 债券/货币 ===
    "511880", "511990", "159765",                        # 银华日利/华宝添益
    # === 央企/国企 ===
    "512950", "510050", "159930",                        # 央企结构调整
    # === 化工/建材 ===
    "516020", "159745", "159610",                        # 化工ETF/建材ETF
    # === 碳中和 ===
    "159639", "159790", "159885",                        # 碳中和ETF
    # === 其他 ===
    "159766", "159827", "516970", "159610",              # 旅游ETF/农业/基建ETF
    "159859", "159992", "159883", "159828", "159841",    # 创新药/医药/器械/医疗/生物
    "159845", "159832", "159952",                        # 中证1000/中证2000
}

# ─── 工具函数 ──────────────────────────────────────────────────────────

def get_prefix(code):
    """6位代码 → 市场前缀"""
    if code.startswith(("6", "5")):
        return "sh"
    elif code.startswith(("0", "1", "3")):
        return "sz"
    return "sz"


def get_secid(code):
    """6位代码 → 东财 secid 格式"""
    market = 1 if code.startswith(("6", "5")) else 0
    return f"{market}.{code}"


# ─── Step 0: 获取全市场ETF列表 ──────────────────────────────────────────

def fetch_all_etfs() -> pd.DataFrame:
    """
    从东方财富 push2 获取全市场ETF列表（含代码、名称、成交额、换手率等）。
    降级方案：腾讯批量行情API
    返回 DataFrame: [code, name, amount, turnover_pct, volume, ...]
    """
    url = "https://push2.eastmoney.com/api/qt/clist/get"
    params = {
        "pn": "1", "pz": "2000", "po": "0", "np": "1",
        "fltt": "2", "invt": "2", "fid": "f62",
        "fs": "m:0+t:6,m:0+t:80,m:0+t:81,m:0+t:82,m:0+t:85",
        "fields": "f12,f14,f2,f3,f4,f62,f68,f69,f70,f8,f20,f21,f115,f100",
    }
    headers = {"User-Agent": UA, "Referer": "https://quote.eastmoney.com/"}

    # 先尝试腾讯 API 获取全量ETF（不封IP，更稳定）
    try:
        df_tencent = _fetch_etfs_from_tencent()
        if not df_tencent.empty and len(df_tencent) > 50:
            print(f"[INFO] 腾讯API获取ETF列表: {len(df_tencent)} 只", file=sys.stderr)
            return df_tencent
    except Exception:
        pass

    # 备选：东财 push2
    try:
        r = requests.get(url, params=params, headers=headers, timeout=30)
        d = r.json()
        items = d.get("data", {}).get("diff", [])
    except Exception as e:
        print(f"[WARN] 东财push2获取ETF列表失败: {e}", file=sys.stderr)
        return _fetch_etfs_from_tencent()

    rows = []
    for item in items:
        code = str(item.get("f12", ""))
        if len(code) != 6:
            continue
        rows.append({
            "code": code,
            "name": str(item.get("f14", "")),
            "price": item.get("f2", 0) or 0,
            "change_pct": item.get("f3", 0) or 0,
            "amount": item.get("f62", 0) or 0,       # 成交额(元)
            "volume": item.get("f68", 0) or 0,        # 成交量(手)
            "amp_pct": item.get("f69", 0) or 0,       # 振幅%
            "turnover_pct": item.get("f70", 0) or 0,  # 换手率%
            "mcap": item.get("f20", 0) or 0,          # 总市值(元)
            "pe": item.get("f100", 0) or 0,           # 市盈率
        })
    df = pd.DataFrame(rows)
    print(f"[INFO] 东财push2获取ETF列表: {len(df)} 只", file=sys.stderr)
    return df


def _fetch_etfs_from_tencent(max_codes: int = 2000) -> pd.DataFrame:
    """
    从腾讯财经批量获取ETF行情。
    使用已知的ETF代码段批量扫描。
    腾讯 qt.gtimg.cn 不封IP，适合批量查询。
    返回: DataFrame [code, name, amount, ...]
    """
    # A股ETF代码段：沪市 510000-519999, 560000-569999, 588000-588999
    # 深市 159000-159999, 162000-162999
    ranges = [
        (510000, 519999),   # 沪市ETF主要代码段
        (560000, 560999),   # 沪市ETF新代码段
        (588000, 588999),   # 科创板ETF
        (159000, 159999),   # 深市ETF
        (162000, 162999),   # 深市LOF/ETF
    ]

    rows = []
    batch_size = 100  # 腾讯单次可查100个

    for lo, hi in ranges:
        all_codes = [str(c) for c in range(lo, hi + 1)]
        for start in range(0, len(all_codes), batch_size):
            batch = all_codes[start:start + batch_size]
            prefixed = [f"{get_prefix(c)}{c}" for c in batch]
            url = "https://qt.gtimg.cn/q=" + ",".join(prefixed)
            try:
                req = urllib.request.Request(url)
                req.add_header("User-Agent", UA)
                resp = urllib.request.urlopen(req, timeout=15)
                data = resp.read().decode("gbk")
                for line in data.strip().split(";"):
                    if not line.strip() or "=" not in line or '"' not in line:
                        continue
                    # 腾讯格式: v_sh510050="1~上证50ETF~510050~..."
                    key = line.split("=")[0].split("_")[-1]  # "sh510050"
                    code = key[2:]  # "510050"
                    if len(code) != 6 or not code.isdigit():
                        continue
                    vals = line.split('"')[1].split("~")
                    if len(vals) < 50:
                        continue
                    name = vals[1]
                    # 只保留名称含 ETF / LOF 的基金
                    if not any(kw in name for kw in ["ETF", "LOF", "ET", "指数"]):
                        continue
                    amount_wan = float(vals[37]) if vals[37] else 0
                    rows.append({
                        "code": code,
                        "name": name,
                        "price": float(vals[3]) if vals[3] else 0,
                        "amount": amount_wan * 1e4,  # 万元→元
                        "turnover_pct": float(vals[38]) if vals[38] else 0,
                        "mcap": float(vals[44]) if vals[44] else 0 * 1e8,  # 亿→元
                    })
            except Exception:
                pass
            time.sleep(0.15)
            if len(rows) >= max_codes:
                break
        if len(rows) >= max_codes:
            break

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    # 去重
    df = df.drop_duplicates(subset="code")
    df = df.sort_values("amount", ascending=False).reset_index(drop=True)
    total_scan = sum(hi - lo + 1 for lo, hi in ranges)
    print(f"  [腾讯] 扫描 {total_scan} 个代码 → 发现 {len(df)} 只ETF",
          file=sys.stderr)
    return df


# ─── Step 1: 获取腾讯日K线 ──────────────────────────────────────────────

def tencent_kline(code: str, count: int = 100) -> pd.DataFrame:
    """
    腾讯日K线（前复权），优先 qfqday，降级到 day。
    返回: DataFrame [date, open, high, low, close, volume]
    """
    prefix = get_prefix(code)
    url = "http://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
    params = {'param': f"{prefix}{code},day,,,{max(count, 5)},qfq"}
    headers = {"User-Agent": UA}
    try:
        r = requests.get(url, params=params, headers=headers, timeout=15)
        data = r.json()
        if data.get('code') != 0:
            return pd.DataFrame()
        sub = data.get('data', {}).get(f"{prefix}{code}", {})
        # qfqday=前复权, day=不复权 — ETF 两种都可能用
        bars = sub.get('qfqday') or sub.get('day') or sub.get('mfqday')
        if not bars:
            return pd.DataFrame()
        rows = []
        for b in bars:
            vol = b[5]
            if isinstance(vol, dict):  # 行末分红附注
                vol = 0
            rows.append({
                'date': b[0],
                'open': float(b[1]),
                'close': float(b[2]),
                'high': float(b[3]),
                'low': float(b[4]),
                'volume': float(vol),
            })
        df = pd.DataFrame(rows)
        df['date'] = pd.to_datetime(df['date'])
        return df.sort_values('date').reset_index(drop=True)
    except Exception as e:
        return pd.DataFrame()


# ─── Step 1b: 构建候选池 ───────────────────────────────────────────────

def build_candidate_pool(etf_df: pd.DataFrame, min_amount_yi: float = 0.5, top_n: int = 100) -> set:
    """
    双池融合：
    - 静态核心池：预定义130+ ETF
    - 动态流动性池：全市场日均成交额 > min_amount_yi(亿) 的前 top_n 名
    返回: 去重后的候选代码集合
    """
    # 静态池
    static_set = set(code for code in STATIC_POOL if code in etf_df['code'].values)

    # 动态池：按成交额降序取前 top_n
    dynamic_df = etf_df[etf_df['amount'] >= min_amount_yi * 1e8].copy()
    dynamic_df = dynamic_df.sort_values('amount', ascending=False).head(top_n)
    dynamic_set = set(dynamic_df['code'].values)

    # 并集
    union_set = static_set | dynamic_set
    print(f"[INFO] 静态核心池: {len(static_set)} 只 | 动态流动性池: {len(dynamic_set)} 只 | 并集去重: {len(union_set)} 只",
          file=sys.stderr)
    return union_set, static_set, dynamic_set


# ─── Step 2: 趋势确认（双均线）────────────────────────────────────────

def check_trend(df_kline: pd.DataFrame) -> tuple:
    """
    第一轮·趋势确认
    条件：收盘价 > MA20 且 MA20 > MA60
    返回: (passed: bool, ma20: float, ma60: float, details: dict)
    """
    if df_kline.empty or len(df_kline) < 61:
        return False, 0, 0, {
            "reason": f"数据不足({len(df_kline)}行, 需61天)",
            "close": 0, "ma20": 0, "ma60": 0,
            "last_close_gt_ma20": False, "ma20_gt_ma60": False,
        }

    closes = df_kline['close'].values
    ma20 = np.mean(closes[-20:])
    ma60 = np.mean(closes[-60:])
    last_close = closes[-1]

    passed = last_close > ma20 > ma60
    return passed, ma20, ma60, {
        "close": float(f"{last_close:.4f}"),
        "ma20": float(f"{ma20:.4f}"),
        "ma60": float(f"{ma60:.4f}"),
        "last_close_gt_ma20": last_close > ma20,
        "ma20_gt_ma60": ma20 > ma60,
    }


# ─── Step 3: R² 平滑动量评分 ──────────────────────────────────────────

def calc_r2_momentum(df_kline: pd.DataFrame) -> dict:
    """
    第二轮·R²平滑动量打分（策略灵魂）
    计算过去25个交易日的收益率，做线性回归。
    评分 = 25日年化收益率 × R²
    - 稳步上行（R²高）：收益系数被放大
    - 过山车（R²低）：收益系数被惩罚
    """
    if df_kline.empty or len(df_kline) < 30:
        return {"score": -999, "annual_return": 0, "r_squared": 0,
                "reason": f"数据不足({len(df_kline)})"}

    # 取最近25个交易日
    recent = df_kline.tail(25)
    prices = recent['close'].values

    # 25日收益率
    period_return = (prices[-1] - prices[0]) / prices[0] if prices[0] > 0 else 0

    # 线性回归：斜率 × R²
    x = np.arange(len(prices))
    slope, intercept, r_value, p_value, std_err = sp_stats.linregress(x, prices)

    r_squared = r_value ** 2

    # 年化收益率(按250个交易日)
    annual_return = period_return * (250 / 25)

    # 核心评分 = 年化收益率 × R²
    score = annual_return * r_squared

    return {
        "score": float(f"{score:.6f}"),
        "annual_return": float(f"{annual_return:.4f}"),
        "r_squared": float(f"{r_squared:.4f}"),
        "period_return_25d": float(f"{period_return:.4f}"),
        "slope": float(f"{slope:.4f}"),
        "price_start": float(f"{prices[0]:.4f}"),
        "price_end": float(f"{prices[-1]:.4f}"),
    }


# ─── Step 4: 成交量排雷 ───────────────────────────────────────────────

def check_volume_trap(df_kline: pd.DataFrame) -> dict:
    """
    第三轮·成交量排雷
    今日成交量 > 过去5日均值 × 2.5 → 剔除（主力分歧信号）
    返回: {passed: bool, vol_today, vol_avg_5d, ratio}
    """
    if df_kline.empty or len(df_kline) < 6:
        return {"passed": False, "reason": "数据不足"}

    vols = df_kline['volume'].values
    vol_today = float(vols[-1])
    vol_avg_5d = float(np.mean(vols[-6:-1]))  # 前5日均量（不含今日）
    ratio = vol_today / vol_avg_5d if vol_avg_5d > 0 else 0

    passed = ratio < 2.5
    return {
        "passed": passed,
        "vol_today": vol_today,
        "vol_avg_5d": vol_avg_5d,
        "ratio": float(f"{ratio:.2f}"),
    }


# ─── 主流程 ─────────────────────────────────────────────────────────────

def run_screening(etf_df: pd.DataFrame, top_n: int = 20,
                  max_workers: int = 3, verbose: bool = True):
    """
    执行完整的三轮筛选流程。
    返回: 排序后的 DataFrame
    """
    # 1. 构建候选池
    union_set, static_set, dynamic_set = build_candidate_pool(etf_df)
    candidates = list(union_set)

    print(f"[INFO] 开始扫描 {len(candidates)} 只候选ETF...", file=sys.stderr)
    start_ts = time.time()

    results = []
    for idx, code in enumerate(candidates):
        if verbose and (idx + 1) % 10 == 0:
            elapsed = time.time() - start_ts
            eta = elapsed / (idx + 1) * (len(candidates) - idx - 1)
            print(f"[PROGRESS] {idx+1}/{len(candidates)} | 已用{elapsed:.0f}s | 预计剩余{eta:.0f}s",
                  file=sys.stderr)

        # 获取ETF的基本信息
        etf_info = etf_df[etf_df['code'] == code]
        name = etf_info['name'].values[0] if not etf_info.empty else ""

        # 获取日K线
        df_k = tencent_kline(code, count=80)
        if df_k.empty:
            continue

        # Round 1: 趋势确认
        trend_pass, ma20, ma60, trend_detail = check_trend(df_k)
        if not trend_pass:
            continue

        # Round 2: R²动量评分
        momentum = calc_r2_momentum(df_k)
        if momentum["score"] <= 0:
            continue

        # Round 3: 成交量排雷
        vol_check = check_volume_trap(df_k)
        if not vol_check["passed"]:
            continue

        # 全部通过 → 记录结果
        is_static = code in static_set
        results.append({
            "code": code,
            "name": name,
            "score": momentum["score"],
            "annual_return": momentum["annual_return"],
            "r_squared": momentum["r_squared"],
            "ma20": trend_detail["ma20"],
            "ma60": trend_detail["ma60"],
            "close": trend_detail["close"],
            "vol_ratio": vol_check["ratio"],
            "in_static_pool": is_static,
            "in_dynamic_pool": code in dynamic_set,
            "pool_tag": "双池" if is_static and code in dynamic_set else ("静态" if is_static else "动态"),
        })

        # 东财防封：请求间隔
        time.sleep(0.15 + random.uniform(0, 0.1))

    elapsed = time.time() - start_ts
    print(f"[INFO] 扫描完成: 候选{len(candidates)}只 → 通过{len(results)}只 | 耗时{elapsed:.0f}s",
          file=sys.stderr)

    if not results:
        return pd.DataFrame()

    df_result = pd.DataFrame(results)
    df_result = df_result.sort_values("score", ascending=False).reset_index(drop=True)
    df_result["rank"] = range(1, len(df_result) + 1)

    return df_result.head(top_n)


# ─── 运行时 ──────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(description="双池融合雷达 ETF 选股策略")
    parser.add_argument("--top-n", type=int, default=20, help="输出前N只（默认20）")
    parser.add_argument("--output-csv", type=str, default="",
                        help="输出CSV文件路径（默认仅打印）")
    parser.add_argument("--min-amount", type=float, default=0.5,
                        help="动态池最低日均成交额（亿，默认0.5）")
    parser.add_argument("--verbose", action="store_true", default=True,
                        help="详细输出")
    args = parser.parse_args()

    print("=" * 60, file=sys.stderr)
    print(f"  双池融合雷达 — ETF 选股策略", file=sys.stderr)
    print(f"  运行时间: {TODAY}", file=sys.stderr)
    print("=" * 60, file=sys.stderr)

    # Step 0: 获取全市场ETF列表
    print("\n[Step 0] 获取全市场ETF列表...", file=sys.stderr)
    etf_df = fetch_all_etfs()
    if etf_df.empty:
        print("[FATAL] 无法获取任何ETF数据，退出", file=sys.stderr)
        return

    # 执行筛选
    print("\n[Step 1-4] 执行三轮筛选...", file=sys.stderr)
    df_result = run_screening(etf_df, top_n=args.top_n, verbose=args.verbose)

    # 输出结果
    print("\n" + "=" * 80)
    print(f"【双池融合雷达】ETF 选股结果 ({TODAY})")
    print("=" * 80)

    if df_result.empty:
        print("\n⚠️  当前无符合全部条件的ETF")
        print("可能原因：大盘弱势（均线空头排列）或市场极度缩量")
        return

    # 打印表格
    print(f"\n{'排名':<4} {'代码':<8} {'名称':<14} {'评分':<10} {'年化收益':<10} {'R²':<8} "
          f"{'MA20':<10} {'MA60':<10} {'现价':<10} {'量比':<8} {'来源':<6}")
    print("-" * 80)
    for _, row in df_result.iterrows():
        print(f"{int(row['rank']):<4} {row['code']:<8} {row['name']:<14} "
              f"{row['score']:<10.4f} {row['annual_return']:<+8.1%} "
              f"{row['r_squared']:<8.4f} {row['ma20']:<10.4f} {row['ma60']:<10.4f} "
              f"{row['close']:<10.4f} {row['vol_ratio']:<8.2f} {row['pool_tag']:<6}")

    print(f"\n✅ 共筛选出 {len(df_result)} 只符合条件ETF")
    print(f"   评分逻辑: 25日年化收益×R²（越高越好）")
    print(f"   筛选条件: 收盘价>MA20>MA60 | 量比<2.5")
    print(f"   ⚠️  本结果仅为量化参考，不构成投资建议")

    # 输出CSV
    if args.output_csv:
        df_result.to_csv(args.output_csv, index=False, encoding="utf-8-sig")
        print(f"\n[OUTPUT] 已保存至: {args.output_csv}", file=sys.stderr)


if __name__ == "__main__":
    main()


# ─── API调用入口 ────────────────────────────────────────────────────────

def _fetch_realtime_quotes(codes: list) -> dict:
    """
    批量获取实时行情（涨跌幅、成交额）

    Args:
        codes: ETF代码列表

    Returns:
        {code: {price, change_pct, amount_wan}}
    """
    import re as _re
    result = {}
    # 腾讯API支持批量查询，每批最多80只
    for i in range(0, len(codes), 80):
        batch = codes[i:i+80]
        tencent_codes = []
        for c in batch:
            tencent_codes.append(f"sh{c}" if c.startswith(('5', '6')) else f"sz{c}")
        url = f"http://qt.gtimg.cn/q={','.join(tencent_codes)}"
        try:
            resp = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
            resp.encoding = "gbk"
            for line in resp.text.strip().split("\n"):
                m = _re.search(r'v_(\w+)="(.+)"', line)
                if not m:
                    continue
                parts = m.group(2).split("~")
                if len(parts) < 50:
                    continue
                code = parts[2]
                price = float(parts[3]) if parts[3] else 0
                change_pct = float(parts[32]) if parts[32] else 0
                amount_wan = float(parts[37]) / 10000 if parts[37] else 0  # 元→万元
                result[code] = {
                    "price": price,
                    "change_pct": change_pct,
                    "amount_wan": round(amount_wan, 2),
                }
        except Exception:
            pass
    return result


async def run_etf_dual_pool_radar(top_n: int = 20, min_score: float = 0.0) -> dict:
    """
    API调用入口函数

    供后端策略执行API调用，返回JSON格式结果。

    Args:
        top_n: 返回结果数量
        min_score: 最低评分阈值

    Returns:
        策略执行结果字典
    """
    import asyncio

    try:
        # Step 0: 获取全市场ETF列表
        etf_df = fetch_all_etfs()
        if etf_df.empty:
            return {
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "universe_size": 0,
                "error": "无法获取ETF数据",
                "results": []
            }

        # 执行筛选（在线程池中运行同步代码）
        df_result = await asyncio.to_thread(
            run_screening, etf_df, top_n=top_n, verbose=False
        )

        # 转换为API返回格式
        results = []
        if not df_result.empty:
            # 获取实时行情（涨跌幅、成交额）
            result_codes = [row["code"] for _, row in df_result.iterrows()]
            realtime = _fetch_realtime_quotes(result_codes)

            for _, row in df_result.iterrows():
                if row.get("score", 0) > min_score:
                    code = row["code"]
                    quote = realtime.get(code, {})
                    results.append({
                        "code": code,
                        "name": row["name"],
                        "price": quote.get("price", float(row.get("close", 0))),
                        "change_pct": quote.get("change_pct", 0),
                        "amount_wan": quote.get("amount_wan", 0),
                        "score": float(row.get("score", 0)),
                        "r_squared": float(row.get("r_squared", 0)),
                        "volume_ratio": float(row.get("vol_ratio", 0)),
                        "annual_return": float(row.get("annual_return", 0)),
                        "pool_tag": row.get("pool_tag", ""),
                    })

        return {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "universe_size": len(etf_df),
            "round1_passed": len(df_result) if not df_result.empty else 0,
            "round2_passed": len(df_result) if not df_result.empty else 0,
            "round3_passed": len(results),
            "results": results[:top_n],
        }

    except Exception as e:
        return {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "universe_size": 0,
            "error": f"策略执行失败: {str(e)}",
            "results": []
        }