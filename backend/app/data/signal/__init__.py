"""
信号层数据接入模块

提供多源（东财、同花顺、百度股市通）实时/准实时信号数据，
包括龙虎榜、资金流向、北向资金、概念板块归属等。
"""

from app.data.signal.eastmoney_signal import (
    eastmoney_datacenter,
    get_dragon_tiger,
    get_daily_dragon_tiger,
    get_lockup_expiry,
    get_industry_ranking,
    get_fund_flow,
)
from app.data.signal.ths_signal import (
    get_hot_stocks,
    get_northbound_realtime,
    get_northbound_history,
    get_consensus_eps,
)
from app.data.signal.baidu_signal import (
    get_concept_blocks,
)

__all__ = [
    # 东财信号层
    "eastmoney_datacenter",
    "get_dragon_tiger",
    "get_daily_dragon_tiger",
    "get_lockup_expiry",
    "get_industry_ranking",
    "get_fund_flow",
    # 同花顺信号层
    "get_hot_stocks",
    "get_northbound_realtime",
    "get_northbound_history",
    "get_consensus_eps",
    # 百度股市通信号层
    "get_concept_blocks",
]
