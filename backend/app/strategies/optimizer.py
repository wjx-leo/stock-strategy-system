"""
策略参数优化器模块

实现策略参数的自动优化，支持:
- 网格搜索 (Grid Search): 遍历所有参数组合
- 参数扫描: 对单个参数进行范围扫描
- 返回最优参数组合

优化目标:
- 最大化总收益率
- 最大化夏普比率
- 最小化最大回撤
- 自定义目标函数
"""

import itertools
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple

import pandas as pd
from loguru import logger


# ============================================================
# 数据结构定义
# ============================================================

class OptimizeTarget(str, Enum):
    """优化目标枚举"""
    TOTAL_RETURN = "total_return"        # 最大化总收益率
    ANNUAL_RETURN = "annual_return"      # 最大化年化收益率
    SHARPE_RATIO = "sharpe_ratio"        # 最大化夏普比率
    WIN_RATE = "win_rate"                # 最大化胜率
    PROFIT_LOSS_RATIO = "profit_loss_ratio"  # 最大化盈亏比
    MIN_DRAWDOWN = "min_drawdown"        # 最小化最大回撤


@dataclass
class ParamRange:
    """
    参数范围定义

    描述单个参数的搜索空间。
    """
    name: str                            # 参数名
    start: float                         # 起始值
    end: float                           # 终止值
    step: float                          # 步长
    param_type: str = "float"            # 参数类型: "int" 或 "float"

    def generate_values(self) -> List[Any]:
        """
        生成参数值列表

        Returns:
            参数值列表
        """
        values = []
        current = self.start
        # 使用容差避免浮点精度问题
        while current <= self.end + 1e-9:
            if self.param_type == "int":
                values.append(int(round(current)))
            else:
                values.append(round(current, 6))
            current += self.step

        # 去重（整数模式下可能出现重复）
        return list(dict.fromkeys(values))


@dataclass
class OptimizeResult:
    """
    单次参数组合的回测结果

    存储一组参数及其对应的回测绩效指标。
    """
    parameters: Dict[str, Any]           # 参数组合
    total_return: float = 0.0            # 总收益率(%)
    annual_return: float = 0.0           # 年化收益率(%)
    max_drawdown: float = 0.0            # 最大回撤(%)
    sharpe_ratio: float = 0.0            # 夏普比率
    win_rate: float = 0.0                # 胜率(%)
    total_trades: int = 0                # 总交易次数
    profit_loss_ratio: float = 0.0       # 盈亏比
    final_capital: float = 0.0           # 最终资金
    custom_score: Optional[float] = None # 自定义评分

    def __repr__(self) -> str:
        return (
            f"OptimizeResult(params={self.parameters}, "
            f"return={self.total_return:.2f}%, "
            f"sharpe={self.sharpe_ratio:.2f}, "
            f"drawdown={self.max_drawdown:.2f}%)"
        )


@dataclass
class OptimizeReport:
    """
    优化报告

    包含所有参数组合的回测结果和最优参数推荐。
    """
    target: OptimizeTarget               # 优化目标
    total_combinations: int              # 总参数组合数
    completed_combinations: int          # 已完成的参数组合数
    failed_combinations: int             # 失败的参数组合数
    best_result: Optional[OptimizeResult] = None   # 最优结果
    all_results: List[OptimizeResult] = field(default_factory=list)  # 所有结果
    elapsed_seconds: float = 0.0         # 耗时（秒）


# ============================================================
# 参数优化器
# ============================================================

class StrategyOptimizer:
    """
    策略参数优化器

    通过网格搜索遍历参数空间，找到最优参数组合。

    使用示例:
        optimizer = StrategyOptimizer()

        # 定义参数范围
        param_ranges = [
            ParamRange("short_period", 3, 10, 1, "int"),
            ParamRange("long_period", 15, 30, 5, "int"),
        ]

        # 回测函数（接收参数字典，返回结果字典）
        def backtest_func(params):
            # ... 执行回测 ...
            return {"total_return": 15.0, "sharpe_ratio": 1.2, ...}

        # 执行优化
        report = optimizer.grid_search(
            param_ranges=param_ranges,
            backtest_func=backtest_func,
            target=OptimizeTarget.SHARPE_RATIO,
        )
    """

    def __init__(self):
        """初始化优化器"""
        pass

    def grid_search(
        self,
        param_ranges: List[ParamRange],
        backtest_func: Callable[[Dict[str, Any]], Dict[str, Any]],
        target: OptimizeTarget = OptimizeTarget.TOTAL_RETURN,
        minimize: bool = False,
        top_n: int = 10,
    ) -> OptimizeReport:
        """
        网格搜索优化

        遍历所有参数组合，执行回测，返回最优参数。

        Args:
            param_ranges: 参数范围列表
            backtest_func: 回测函数，接收参数字典，返回包含绩效指标的字典
                回测函数签名: def backtest_func(params: Dict[str, Any]) -> Dict[str, Any]
                返回字典必须包含与 target 对应的键
            target: 优化目标
            minimize: True 表示最小化目标（如最大回撤），False 表示最大化
            top_n: 保留前 N 个最优结果

        Returns:
            优化报告
        """
        import time
        start_time = time.time()

        # 生成所有参数组合
        param_names = [pr.name for pr in param_ranges]
        param_value_lists = [pr.generate_values() for pr in param_ranges]
        all_combinations = list(itertools.product(*param_value_lists))

        total_count = len(all_combinations)
        logger.info(
            f"开始网格搜索优化: {total_count} 个参数组合，"
            f"优化目标: {target.value}, {'最小化' if minimize else '最大化'}"
        )

        # 执行每个参数组合的回测
        results: List[OptimizeResult] = []
        completed = 0
        failed = 0

        for combo in all_combinations:
            params = dict(zip(param_names, combo))

            try:
                # 执行回测
                backtest_result = backtest_func(params)

                # 构建优化结果
                opt_result = OptimizeResult(
                    parameters=params,
                    total_return=float(backtest_result.get("total_return", 0)),
                    annual_return=float(backtest_result.get("annual_return", 0)),
                    max_drawdown=float(backtest_result.get("max_drawdown", 0)),
                    sharpe_ratio=float(backtest_result.get("sharpe_ratio", 0)),
                    win_rate=float(backtest_result.get("win_rate", 0)),
                    total_trades=int(backtest_result.get("total_trades", 0)),
                    profit_loss_ratio=float(backtest_result.get("profit_loss_ratio", 0)),
                    final_capital=float(backtest_result.get("final_capital", 0)),
                )
                results.append(opt_result)
                completed += 1

                logger.debug(
                    f"参数组合 {params} -> "
                    f"收益={opt_result.total_return:.2f}%, "
                    f"夏普={opt_result.sharpe_ratio:.2f}"
                )

            except Exception as e:
                failed += 1
                logger.warning(f"参数组合 {params} 回测失败: {str(e)}")

        # 按优化目标排序
        target_key = target.value
        results.sort(
            key=lambda r: getattr(r, target_key, 0),
            reverse=not minimize,  # 最小化时升序，最大化时降序
        )

        # 取前 N 个结果
        top_results = results[:top_n]
        best = top_results[0] if top_results else None

        elapsed = time.time() - start_time
        logger.info(
            f"网格搜索完成: {completed}/{total_count} 成功，"
            f"{failed} 失败，耗时 {elapsed:.1f} 秒"
        )
        if best:
            logger.info(f"最优参数: {best.parameters} -> {target_key}={getattr(best, target_key, 0):.4f}")

        return OptimizeReport(
            target=target,
            total_combinations=total_count,
            completed_combinations=completed,
            failed_combinations=failed,
            best_result=best,
            all_results=top_results,
            elapsed_seconds=elapsed,
        )

    def param_scan(
        self,
        param_name: str,
        scan_range: ParamRange,
        base_params: Dict[str, Any],
        backtest_func: Callable[[Dict[str, Any]], Dict[str, Any]],
        target: OptimizeTarget = OptimizeTarget.TOTAL_RETURN,
        minimize: bool = False,
    ) -> List[OptimizeResult]:
        """
        单参数扫描

        固定其他参数，仅对指定参数进行范围扫描，用于观察参数敏感性。

        Args:
            param_name: 要扫描的参数名
            scan_range: 扫描范围
            base_params: 其他参数的固定值
            backtest_func: 回测函数
            target: 优化目标
            minimize: 是否最小化目标

        Returns:
            扫描结果列表（按目标值排序）
        """
        scan_values = scan_range.generate_values()
        logger.info(f"开始参数扫描: {param_name}，扫描值: {scan_values}")

        results: List[OptimizeResult] = []

        for value in scan_values:
            params = base_params.copy()
            params[param_name] = value

            try:
                backtest_result = backtest_func(params)
                opt_result = OptimizeResult(
                    parameters=params,
                    total_return=float(backtest_result.get("total_return", 0)),
                    annual_return=float(backtest_result.get("annual_return", 0)),
                    max_drawdown=float(backtest_result.get("max_drawdown", 0)),
                    sharpe_ratio=float(backtest_result.get("sharpe_ratio", 0)),
                    win_rate=float(backtest_result.get("win_rate", 0)),
                    total_trades=int(backtest_result.get("total_trades", 0)),
                    profit_loss_ratio=float(backtest_result.get("profit_loss_ratio", 0)),
                    final_capital=float(backtest_result.get("final_capital", 0)),
                )
                results.append(opt_result)

                logger.debug(
                    f"{param_name}={value} -> "
                    f"收益={opt_result.total_return:.2f}%, "
                    f"夏普={opt_result.sharpe_ratio:.2f}"
                )

            except Exception as e:
                logger.warning(f"{param_name}={value} 回测失败: {str(e)}")

        # 按目标排序
        target_key = target.value
        results.sort(
            key=lambda r: getattr(r, target_key, 0),
            reverse=not minimize,
        )

        logger.info(f"参数扫描完成: {len(results)}/{len(scan_values)} 成功")
        return results

    def build_backtest_func(
        self,
        strategy_code: str,
        df: pd.DataFrame,
        initial_capital: float = 1000000.0,
        commission_rate: float = 0.0003,
        stamp_tax_rate: float = 0.001,
        slippage: float = 0.002,
    ) -> Callable[[Dict[str, Any]], Dict[str, Any]]:
        """
        构建回测函数适配器

        将策略代码和数据封装为符合优化器接口的回测函数。
        内部使用 BacktestEngine 执行回测。

        Args:
            strategy_code: 策略 Python 代码
            df: K线数据 DataFrame
            initial_capital: 初始资金
            commission_rate: 手续费率
            stamp_tax_rate: 印花税率
            slippage: 滑点比例

        Returns:
            回测函数，接收参数字典返回结果字典
        """
        # 延迟导入避免循环依赖
        from app.backtest.engine import BacktestEngine

        def backtest_func(params: Dict[str, Any]) -> Dict[str, Any]:
            """执行单次回测"""
            engine = BacktestEngine(
                initial_capital=initial_capital,
                commission_rate=commission_rate,
                stamp_tax_rate=stamp_tax_rate,
                slippage=slippage,
            )
            result = engine.run(strategy_code, df, params)
            return {
                "total_return": result.get("total_return", 0),
                "annual_return": result.get("annual_return", 0),
                "max_drawdown": result.get("max_drawdown", 0),
                "sharpe_ratio": result.get("sharpe_ratio", 0),
                "win_rate": result.get("win_rate", 0),
                "total_trades": result.get("total_trades", 0),
                "profit_loss_ratio": result.get("profit_loss_ratio", 0),
                "final_capital": result.get("final_capital", 0),
            }

        return backtest_func
