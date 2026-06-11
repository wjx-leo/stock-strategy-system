"""
ETF动量交易策略（回测版）
========================
基于双池融合雷达的筛选逻辑，生成买入/卖出交易信号。

买入条件：
  1. 趋势确认：收盘价 > 20日均线 且 20日均线 > 60日均线
  2. 动量评分：25日年化收益率 × R²优度系数 > 阈值
  3. 成交量正常：当日成交量 <= 5日均量 × 2.5

卖出条件：
  1. 硬止损：亏损达-8%无条件清仓
  2. 量能离场：成交量 > 5日均量 × 2.5倍
  3. 动量失冠换仓：当前ETF不再是动量第一（需多标的支持）

沙箱预加载: np(numpy), pd(pandas), df(数据), parameters(参数)
"""


def _rolling_mean(arr, window):
    """计算滚动均值"""
    result = np.full(len(arr), np.nan)
    for i in range(window - 1, len(arr)):
        result[i] = np.mean(arr[i - window + 1:i + 1])
    return result


def _calc_r_squared(closes):
    """
    计算R²优度系数和斜率
    对收盘价取对数后做线性回归，R²衡量趋势的稳定性
    """
    n = len(closes)
    if n < 3:
        return 0.0, 0.0
    log_prices = np.log(closes)
    x = np.arange(n)
    x_mean = np.mean(x)
    y_mean = np.mean(log_prices)
    ss_xy = np.sum((x - x_mean) * (log_prices - y_mean))
    ss_xx = np.sum((x - x_mean) ** 2)
    ss_yy = np.sum((log_prices - y_mean) ** 2)
    if ss_xx == 0 or ss_yy == 0:
        return 0.0, 0.0
    slope = ss_xy / ss_xx
    r_squared = (ss_xy ** 2) / (ss_xx * ss_yy)
    return r_squared, slope


# ─── 策略参数 ───
ma_short = int(parameters.get("ma_short", 20))          # 短期均线周期
ma_long = int(parameters.get("ma_long", 60))            # 长期均线周期
lookback = int(parameters.get("lookback", 25))          # R²动量回看周期（25日）
momentum_threshold = float(parameters.get("momentum_threshold", 0.1))  # 动量评分阈值
vol_ratio_buy = float(parameters.get("vol_ratio_buy", 2.5))    # 买入时量比上限
vol_ratio_sell = float(parameters.get("vol_ratio_sell", 2.5))   # 卖出时量比触发线
stop_loss_pct = float(parameters.get("stop_loss_pct", -0.08))   # 硬止损线 -8%

# ─── 数据校验 ───
min_rows = max(ma_long, lookback) + 5
if len(df) < min_rows:
    signals = []
else:
    # 排序数据
    df_sorted = df.sort_index()
    closes = df_sorted["close"].values.astype(float)
    volumes = df_sorted["volume"].values.astype(float) if "volume" in df_sorted.columns else np.ones(len(df_sorted))

    # 计算技术指标
    ma_short_arr = _rolling_mean(closes, ma_short)
    ma_long_arr = _rolling_mean(closes, ma_long)
    vol_ma5 = _rolling_mean(volumes, 5)

    signals = []
    in_position = False       # 是否持仓
    entry_price = 0.0         # 买入价格

    for i in range(ma_long + 1, len(df_sorted)):
        current_close = closes[i]
        current_ma_short = ma_short_arr[i]
        current_ma_long = ma_long_arr[i]

        if np.isnan(current_ma_short) or np.isnan(current_ma_long):
            continue

        date_str = str(df_sorted.index[i])[:10]

        # ─── 持仓中：检查卖出条件 ───
        if in_position:
            pnl_pct = (current_close - entry_price) / entry_price

            # 卖出条件1：硬止损 -8%
            if pnl_pct <= stop_loss_pct:
                emit_sell_signal(date_str, current_close, reason=f"硬止损({pnl_pct*100:.1f}%)")
                in_position = False
                continue

            # 卖出条件2：量能离场（成交量 > 5日均量 × 2.5倍）
            current_vol = volumes[i]
            current_vol_ma5 = vol_ma5[i]
            if current_vol_ma5 > 0 and current_vol > current_vol_ma5 * vol_ratio_sell:
                emit_sell_signal(date_str, current_close, reason=f"量能离场(量比={current_vol/current_vol_ma5:.2f})")
                in_position = False
                continue

            # 卖出条件3：趋势破坏（收盘价跌破短期均线）
            if current_close < current_ma_short:
                emit_sell_signal(date_str, current_close, reason=f"趋势破坏(收盘<{ma_short}日均线)")
                in_position = False
                continue

        # ─── 空仓：检查买入条件 ───
        else:
            # 条件1：趋势确认（收盘价 > MA20 且 MA20 > MA60）
            trend_up = current_close > current_ma_short and current_ma_short > current_ma_long
            if not trend_up:
                continue

            # 条件2：动量评分（25日年化收益率 × R²）
            start_idx = max(0, i - lookback + 1)
            window_closes = closes[start_idx:i + 1]
            if len(window_closes) < 10:
                continue

            r_squared, slope = _calc_r_squared(window_closes)
            total_return = (window_closes[-1] / window_closes[0]) - 1
            years = len(window_closes) / 250
            annual_return = ((1 + total_return) ** (1 / years) - 1) if years > 0 else 0
            momentum_score = annual_return * r_squared

            if momentum_score <= momentum_threshold:
                continue

            # 条件3：成交量正常（当日成交量 <= 5日均量 × 2.5倍）
            current_vol = volumes[i]
            current_vol_ma5 = vol_ma5[i]
            if current_vol_ma5 > 0 and current_vol > current_vol_ma5 * vol_ratio_buy:
                continue

            # 所有条件满足，发出买入信号
            emit_buy_signal(
                date_str, current_close,
                reason=f"趋势确认+动量达标(score={momentum_score:.4f}, R²={r_squared:.4f})"
            )
            in_position = True
            entry_price = current_close
