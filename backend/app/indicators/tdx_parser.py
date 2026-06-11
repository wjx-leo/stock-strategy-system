"""
通达信公式语法解析器模块

实现通达信公式语法的词法分析、语法解析和执行计算。
支持的语法特性:
- 基础运算: +, -, *, /
- 比较运算: >, <, >=, <=, =, <>
- 逻辑运算: AND, OR, NOT
- 括号分组: ( )
- 内置函数: MA, EMA, SMA, REF, HHV, LLV, CROSS, BARSLAST, COUNT, EVERY, EXIST
- 数据引用: CLOSE, OPEN, HIGH, LOW, VOL, AMOUNT
- 常量和赋值

使用示例:
    parser = TdxParser()
    result = parser.execute_formula("MA(CLOSE, 5)", df)
"""

import re
import enum
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd
from loguru import logger


# ============================================================
# 词法分析器 (Tokenizer)
# ============================================================

class TokenType(enum.Enum):
    """Token 类型枚举"""
    NUMBER = "NUMBER"           # 数字常量 (如 5, 3.14)
    IDENT = "IDENT"             # 标识符 (函数名或变量名)
    PLUS = "PLUS"               # +
    MINUS = "MINUS"             # -
    MULTIPLY = "MULTIPLY"       # *
    DIVIDE = "DIVIDE"           # /
    LPAREN = "LPAREN"           # (
    RPAREN = "RPAREN"           # )
    COMMA = "COMMA"             # ,
    GT = "GT"                   # >
    LT = "LT"                   # <
    GTE = "GTE"                 # >=
    LTE = "LTE"                 # <=
    EQ = "EQ"                   # =
    NEQ = "NEQ"                 # <>
    ASSIGN = "ASSIGN"           # := (赋值)
    EOF = "EOF"                 # 输入结束


class Token:
    """词法 Token 数据结构"""

    __slots__ = ("type", "value", "position")

    def __init__(self, type_: TokenType, value: str, position: int = 0):
        self.type = type_
        self.value = value
        self.position = position

    def __repr__(self) -> str:
        return f"Token({self.type}, '{self.value}', pos={self.position})"


class Tokenizer:
    """
    通达信公式词法分析器

    将公式字符串拆分为 Token 序列，支持:
    - 浮点数和整数
    - 标识符（变量名/函数名，大小写不敏感）
    - 运算符和分隔符
    - 空白字符跳过
    """

    # 关键字集合（逻辑运算符，大小写不敏感）
    KEYWORDS = {"AND", "OR", "NOT"}

    # 双字符运算符优先匹配表
    TWO_CHAR_OPS = {
        ">=": TokenType.GTE,
        "<=": TokenType.LTE,
        "<>": TokenType.NEQ,
        ":=": TokenType.ASSIGN,
    }

    # 单字符运算符映射表
    SINGLE_CHAR_OPS = {
        "+": TokenType.PLUS,
        "-": TokenType.MINUS,
        "*": TokenType.MULTIPLY,
        "/": TokenType.DIVIDE,
        "(": TokenType.LPAREN,
        ")": TokenType.RPAREN,
        ",": TokenType.COMMA,
        ">": TokenType.GT,
        "<": TokenType.LT,
        "=": TokenType.EQ,
    }

    # 语句分隔符（不生成 Token，仅跳过并记录位置）
    STATEMENT_SEP = ";"

    def tokenize(self, formula: str) -> List[Token]:
        """
        将公式字符串拆分为 Token 列表

        Args:
            formula: 通达信公式字符串，如 "MA(CLOSE, 5) + EMA(CLOSE, 10)"

        Returns:
            Token 列表，末尾追加 EOF Token

        Raises:
            ValueError: 遇到无法识别的字符时抛出
        """
        tokens: List[Token] = []
        pos = 0
        length = len(formula)

        while pos < length:
            ch = formula[pos]

            # 跳过空白字符和语句分隔符
            if ch in (" ", "\t", "\n", "\r", ";"):
                pos += 1
                continue

            # 尝试匹配数字（整数或浮点数）
            if ch.isdigit() or (ch == "." and pos + 1 < length and formula[pos + 1].isdigit()):
                token, pos = self._read_number(formula, pos)
                tokens.append(token)
                continue

            # 尝试匹配标识符（字母或下划线开头）
            if ch.isalpha() or ch == "_":
                token, pos = self._read_identifier(formula, pos)
                tokens.append(token)
                continue

            # 尝试匹配双字符运算符（如 >=, <=, <>, :=）
            if pos + 1 < length:
                two_char = formula[pos:pos + 2]
                if two_char in self.TWO_CHAR_OPS:
                    tokens.append(Token(self.TWO_CHAR_OPS[two_char], two_char, pos))
                    pos += 2
                    continue

            # 匹配单字符运算符
            if ch in self.SINGLE_CHAR_OPS:
                tokens.append(Token(self.SINGLE_CHAR_OPS[ch], ch, pos))
                pos += 1
                continue

            # 无法识别的字符
            raise ValueError(f"词法分析错误: 无法识别字符 '{ch}'，位置: {pos}")

        # 追加 EOF Token
        tokens.append(Token(TokenType.EOF, "", pos))
        return tokens

    def _read_number(self, formula: str, pos: int) -> Tuple[Token, int]:
        """
        读取数字 Token（支持整数和浮点数）

        Args:
            formula: 公式字符串
            pos: 当前读取位置

        Returns:
            (Token, 新位置) 元组
        """
        start = pos
        has_dot = False

        while pos < len(formula):
            ch = formula[pos]
            if ch.isdigit():
                pos += 1
            elif ch == "." and not has_dot:
                has_dot = True
                pos += 1
            else:
                break

        return Token(TokenType.NUMBER, formula[start:pos], start), pos

    def _read_identifier(self, formula: str, pos: int) -> Tuple[Token, int]:
        """
        读取标识符 Token（函数名或变量名）

        Args:
            formula: 公式字符串
            pos: 当前读取位置

        Returns:
            (Token, 新位置) 元组
        """
        start = pos

        while pos < len(formula):
            ch = formula[pos]
            if ch.isalnum() or ch == "_":
                pos += 1
            else:
                break

        value = formula[start:pos].upper()  # 统一转大写（通达信语法大小写不敏感）
        return Token(TokenType.IDENT, value, start), pos


# ============================================================
# 语法解析器 (Parser) - AST 节点定义
# ============================================================

class ASTNode:
    """AST 节点基类"""
    pass


class NumberNode(ASTNode):
    """数字常量节点"""

    def __init__(self, value: float):
        self.value = value

    def __repr__(self) -> str:
        return f"Num({self.value})"


class VariableNode(ASTNode):
    """变量引用节点（如 CLOSE, OPEN 等）"""

    def __init__(self, name: str):
        self.name = name

    def __repr__(self) -> str:
        return f"Var({self.name})"


class BinaryOpNode(ASTNode):
    """二元运算节点（+、-、*、/、>、<、>=、<=、=、<>、AND、OR）"""

    def __init__(self, op: str, left: ASTNode, right: ASTNode):
        self.op = op
        self.left = left
        self.right = right

    def __repr__(self) -> str:
        return f"({self.left} {self.op} {self.right})"


class UnaryOpNode(ASTNode):
    """一元运算节点（负号、NOT）"""

    def __init__(self, op: str, operand: ASTNode):
        self.op = op
        self.operand = operand

    def __repr__(self) -> str:
        return f"({self.op}{self.operand})"


class FunctionCallNode(ASTNode):
    """函数调用节点（如 MA(CLOSE, 5)）"""

    def __init__(self, name: str, arguments: List[ASTNode]):
        self.name = name
        self.arguments = arguments

    def __repr__(self) -> str:
        args_str = ", ".join(str(a) for a in self.arguments)
        return f"{self.name}({args_str})"


class AssignNode(ASTNode):
    """赋值节点（如 MA5 := MA(CLOSE, 5)）"""

    def __init__(self, name: str, value: ASTNode):
        self.name = name
        self.value = value

    def __repr__(self) -> str:
        return f"{self.name} := {self.value}"


# ============================================================
# 语法解析器 (Parser) - 递归下降解析
# ============================================================

class Parser:
    """
    通达信公式语法解析器

    采用递归下降法将 Token 序列解析为 AST（抽象语法树）。
    运算符优先级（从低到高）:
        1. OR
        2. AND
        3. NOT
        4. 比较: >, <, >=, <=, =, <>
        5. 加减: +, -
        6. 乘除: *, /
        7. 一元: - (取负)
        8. 括号/函数调用/变量
    """

    def __init__(self, tokens: List[Token]):
        """
        初始化解析器

        Args:
            tokens: Token 列表（末尾必须是 EOF）
        """
        self.tokens = tokens
        self.pos = 0

    def _current(self) -> Token:
        """获取当前 Token"""
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return Token(TokenType.EOF, "", self.pos)

    def _advance(self) -> Token:
        """前进到下一个 Token 并返回当前 Token"""
        token = self._current()
        self.pos += 1
        return token

    def _expect(self, type_: TokenType) -> Token:
        """
        期望当前 Token 为指定类型，匹配成功则前进

        Args:
            type_: 期望的 Token 类型

        Returns:
            匹配到的 Token

        Raises:
            ValueError: Token 类型不匹配
        """
        token = self._current()
        if token.type != type_:
            raise ValueError(
                f"语法错误: 期望 {type_.value}，实际得到 {token.type.value}('{token.value}')，"
                f"位置: {token.position}"
            )
        return self._advance()

    def parse(self) -> List[ASTNode]:
        """
        解析整个公式，返回语句列表

        通达信公式由多个语句组成，语句之间用分号分隔。
        赋值语句格式: VAR_NAME := expression
        输出语句格式: expression

        Returns:
            AST 节点列表
        """
        statements: List[ASTNode] = []

        while self._current().type != TokenType.EOF:
            node = self._parse_statement()
            statements.append(node)

        return statements

    def _parse_statement(self) -> ASTNode:
        """
        解析单个语句

        判断是否为赋值语句（VAR := expr）或表达式语句

        Returns:
            AST 节点
        """
        # 检查是否为赋值语句: IDENT := expression
        if (self._current().type == TokenType.IDENT
                and self.pos + 1 < len(self.tokens)
                and self.tokens[self.pos + 1].type == TokenType.ASSIGN):
            name_token = self._advance()  # 变量名
            self._advance()  # 跳过 :=
            value = self._parse_or_expr()
            return AssignNode(name_token.value, value)

        # 普通表达式语句
        return self._parse_or_expr()

    def _parse_or_expr(self) -> ASTNode:
        """解析 OR 逻辑表达式"""
        left = self._parse_and_expr()

        while self._current().type == TokenType.IDENT and self._current().value == "OR":
            self._advance()
            right = self._parse_and_expr()
            left = BinaryOpNode("OR", left, right)

        return left

    def _parse_and_expr(self) -> ASTNode:
        """解析 AND 逻辑表达式"""
        left = self._parse_not_expr()

        while self._current().type == TokenType.IDENT and self._current().value == "AND":
            self._advance()
            right = self._parse_not_expr()
            left = BinaryOpNode("AND", left, right)

        return left

    def _parse_not_expr(self) -> ASTNode:
        """解析 NOT 逻辑表达式"""
        if self._current().type == TokenType.IDENT and self._current().value == "NOT":
            self._advance()
            operand = self._parse_comparison()
            return UnaryOpNode("NOT", operand)
        return self._parse_comparison()

    def _parse_comparison(self) -> ASTNode:
        """解析比较表达式（>, <, >=, <=, =, <>）"""
        left = self._parse_additive()

        comparison_ops = {
            TokenType.GT: ">",
            TokenType.LT: "<",
            TokenType.GTE: ">=",
            TokenType.LTE: "<=",
            TokenType.EQ: "=",
            TokenType.NEQ: "<>",
        }

        while self._current().type in comparison_ops:
            op_token = self._advance()
            right = self._parse_additive()
            left = BinaryOpNode(comparison_ops[op_token.type], left, right)

        return left

    def _parse_additive(self) -> ASTNode:
        """解析加减表达式"""
        left = self._parse_multiplicative()

        while self._current().type in (TokenType.PLUS, TokenType.MINUS):
            op_token = self._advance()
            right = self._parse_multiplicative()
            left = BinaryOpNode(op_token.value, left, right)

        return left

    def _parse_multiplicative(self) -> ASTNode:
        """解析乘除表达式"""
        left = self._parse_unary()

        while self._current().type in (TokenType.MULTIPLY, TokenType.DIVIDE):
            op_token = self._advance()
            right = self._parse_unary()
            left = BinaryOpNode(op_token.value, left, right)

        return left

    def _parse_unary(self) -> ASTNode:
        """解析一元表达式（取负、NOT）"""
        # 负号
        if self._current().type == TokenType.MINUS:
            self._advance()
            operand = self._parse_primary()
            return UnaryOpNode("-", operand)

        # 正号（忽略）
        if self._current().type == TokenType.PLUS:
            self._advance()
            return self._parse_primary()

        return self._parse_primary()

    def _parse_primary(self) -> ASTNode:
        """
        解析基本表达式（数字、变量、函数调用、括号表达式）

        Returns:
            AST 节点
        """
        token = self._current()

        # 数字常量
        if token.type == TokenType.NUMBER:
            self._advance()
            return NumberNode(float(token.value))

        # 标识符: 可能是变量引用或函数调用
        if token.type == TokenType.IDENT:
            self._advance()

            # 判断是否为函数调用: IDENT(...)
            if self._current().type == TokenType.LPAREN:
                return self._parse_function_call(token.value)

            # 变量引用
            return VariableNode(token.value)

        # 括号表达式
        if token.type == TokenType.LPAREN:
            self._advance()
            expr = self._parse_or_expr()
            self._expect(TokenType.RPAREN)
            return expr

        raise ValueError(
            f"语法错误: 期望表达式，实际得到 {token.type.value}('{token.value}')，"
            f"位置: {token.position}"
        )

    def _parse_function_call(self, func_name: str) -> FunctionCallNode:
        """
        解析函数调用

        Args:
            func_name: 函数名

        Returns:
            函数调用 AST 节点
        """
        self._expect(TokenType.LPAREN)

        arguments: List[ASTNode] = []

        # 解析参数列表
        if self._current().type != TokenType.RPAREN:
            arguments.append(self._parse_or_expr())
            while self._current().type == TokenType.COMMA:
                self._advance()  # 跳过逗号
                arguments.append(self._parse_or_expr())

        self._expect(TokenType.RPAREN)
        return FunctionCallNode(func_name, arguments)


# ============================================================
# AST 求值器 (Evaluator)
# ============================================================

class Evaluator:
    """
    AST 求值器

    遍历 AST 节点树，在给定的 DataFrame 数据上计算表达式的值。
    维护一个变量上下文，用于存储中间变量和最终结果。
    """

    # 通达信数据引用字段映射
    DATA_FIELDS = {
        "CLOSE": "close",
        "OPEN": "open",
        "HIGH": "high",
        "LOW": "low",
        "VOL": "volume",
        "VOLUME": "volume",
        "AMOUNT": "amount",
    }

    # 支持的内置函数集合
    BUILTIN_FUNCTIONS = {
        "MA", "EMA", "SMA", "REF", "HHV", "LLV",
        "CROSS", "BARSLAST", "COUNT", "EVERY", "EXIST",
    }

    def __init__(self, df: pd.DataFrame):
        """
        初始化求值器

        Args:
            df: 包含 OHLCV 数据的 DataFrame
        """
        self.df = df
        # 变量上下文: 存储赋值变量和中间结果
        self.variables: Dict[str, pd.Series] = {}

    def evaluate_statements(self, statements: List[ASTNode]) -> Dict[str, pd.Series]:
        """
        执行语句列表，返回所有输出结果

        Args:
            statements: AST 节点列表

        Returns:
            结果字典，键为变量名，值为计算结果 Series
        """
        outputs: Dict[str, pd.Series] = {}
        last_result = None

        for i, stmt in enumerate(statements):
            if isinstance(stmt, AssignNode):
                # 赋值语句: 计算值并存入变量上下文
                value = self._evaluate(stmt.value)
                self.variables[stmt.name] = value
                outputs[stmt.name] = value
            else:
                # 输出语句: 计算值并生成输出名
                value = self._evaluate(stmt)
                last_result = value
                # 自动命名为 OUTPUT_0, OUTPUT_1, ...
                output_name = f"OUTPUT_{len(outputs)}"
                outputs[output_name] = value

        return outputs

    def _evaluate(self, node: ASTNode) -> pd.Series:
        """
        递归求值 AST 节点

        Args:
            node: 待求值的 AST 节点

        Returns:
            计算结果 Series

        Raises:
            ValueError: 不支持的节点类型或函数
        """
        # 数字常量: 生成与 DataFrame 等长的常量 Series
        if isinstance(node, NumberNode):
            return pd.Series(node.value, index=self.df.index, dtype=float)

        # 变量引用
        if isinstance(node, VariableNode):
            return self._resolve_variable(node.name)

        # 二元运算
        if isinstance(node, BinaryOpNode):
            return self._evaluate_binary_op(node)

        # 一元运算
        if isinstance(node, UnaryOpNode):
            return self._evaluate_unary_op(node)

        # 函数调用
        if isinstance(node, FunctionCallNode):
            return self._evaluate_function_call(node)

        raise ValueError(f"不支持的 AST 节点类型: {type(node).__name__}")

    def _resolve_variable(self, name: str) -> pd.Series:
        """
        解析变量引用

        优先从变量上下文查找，其次查找数据引用字段。

        Args:
            name: 变量名

        Returns:
            变量对应的 Series

        Raises:
            ValueError: 变量未定义
        """
        # 数据引用字段（CLOSE/OPEN/HIGH/LOW/VOL/AMOUNT）
        if name in self.DATA_FIELDS:
            col_name = self.DATA_FIELDS[name]
            # 尝试查找列（大小写不敏感）
            for col in self.df.columns:
                if col.lower() == col_name:
                    return self.df[col].astype(float)
            raise ValueError(f"数据列 '{col_name}' 不存在于 DataFrame 中")

        # 变量上下文
        if name in self.variables:
            return self.variables[name]

        raise ValueError(f"未定义的变量: {name}")

    def _evaluate_binary_op(self, node: BinaryOpNode) -> pd.Series:
        """
        计算二元运算

        Args:
            node: 二元运算节点

        Returns:
            运算结果 Series
        """
        left = self._evaluate(node.left)
        right = self._evaluate(node.right)

        op = node.op
        if op == "+":
            return left + right
        elif op == "-":
            return left - right
        elif op == "*":
            return left * right
        elif op == "/":
            # 避免除零：分母为 0 时返回 NaN
            return left / right.replace(0, np.nan)
        elif op == ">":
            return (left > right).astype(float)
        elif op == "<":
            return (left < right).astype(float)
        elif op == ">=":
            return (left >= right).astype(float)
        elif op == "<=":
            return (left <= right).astype(float)
        elif op == "=":
            return (left == right).astype(float)
        elif op == "<>":
            return (left != right).astype(float)
        elif op == "AND":
            return ((left != 0) & (right != 0)).astype(float)
        elif op == "OR":
            return ((left != 0) | (right != 0)).astype(float)
        else:
            raise ValueError(f"不支持的二元运算符: {op}")

    def _evaluate_unary_op(self, node: UnaryOpNode) -> pd.Series:
        """
        计算一元运算

        Args:
            node: 一元运算节点

        Returns:
            运算结果 Series
        """
        operand = self._evaluate(node.operand)

        if node.op == "-":
            return -operand
        elif node.op == "NOT":
            return (operand == 0).astype(float)
        else:
            raise ValueError(f"不支持的一元运算符: {node.op}")

    def _evaluate_function_call(self, node: FunctionCallNode) -> pd.Series:
        """
        计算函数调用

        Args:
            node: 函数调用节点

        Returns:
            函数计算结果 Series

        Raises:
            ValueError: 不支持的函数名
        """
        func_name = node.name.upper()
        args = node.arguments

        if func_name == "MA":
            return self._func_ma(args)
        elif func_name == "EMA":
            return self._func_ema(args)
        elif func_name == "SMA":
            return self._func_sma(args)
        elif func_name == "REF":
            return self._func_ref(args)
        elif func_name == "HHV":
            return self._func_hhv(args)
        elif func_name == "LLV":
            return self._func_llv(args)
        elif func_name == "CROSS":
            return self._func_cross(args)
        elif func_name == "BARSLAST":
            return self._func_barslast(args)
        elif func_name == "COUNT":
            return self._func_count(args)
        elif func_name == "EVERY":
            return self._func_every(args)
        elif func_name == "EXIST":
            return self._func_exist(args)
        else:
            raise ValueError(f"不支持的内置函数: {func_name}")

    # ---- 内置函数实现 ----

    def _func_ma(self, args: List[ASTNode]) -> pd.Series:
        """MA(X, N): 简单移动平均"""
        if len(args) != 2:
            raise ValueError("MA 函数需要 2 个参数: MA(X, N)")
        series = self._evaluate(args[0])
        period = int(self._evaluate(args[0]).iloc[-1]) if False else int(self._get_scalar(args[1]))
        if period <= 0:
            raise ValueError(f"MA 周期必须为正整数，当前值: {period}")
        return series.rolling(window=period, min_periods=1).mean()

    def _func_ema(self, args: List[ASTNode]) -> pd.Series:
        """EMA(X, N): 指数移动平均"""
        if len(args) != 2:
            raise ValueError("EMA 函数需要 2 个参数: EMA(X, N)")
        series = self._evaluate(args[0])
        period = int(self._get_scalar(args[1]))
        if period <= 0:
            raise ValueError(f"EMA 周期必须为正整数，当前值: {period}")
        return series.ewm(span=period, adjust=False).mean()

    def _func_sma(self, args: List[ASTNode]) -> pd.Series:
        """SMA(X, N, M): 中国式移动平均"""
        if len(args) != 3:
            raise ValueError("SMA 函数需要 3 个参数: SMA(X, N, M)")
        series = self._evaluate(args[0]).astype(float)
        period = int(self._get_scalar(args[1]))
        weight = int(self._get_scalar(args[2]))
        if period <= 0:
            raise ValueError(f"SMA 周期必须为正整数，当前值: {period}")
        if weight <= 0 or weight > period:
            raise ValueError(f"SMA 权重必须在 1 到 {period} 之间，当前值: {weight}")

        # 逐行递推计算
        result = np.zeros(len(series))
        result[0] = series.iloc[0]
        for i in range(1, len(series)):
            result[i] = (series.iloc[i] * weight + result[i - 1] * (period - weight)) / period
        return pd.Series(result, index=series.index)

    def _func_ref(self, args: List[ASTNode]) -> pd.Series:
        """REF(X, N): 引用 N 周期前的 X 值"""
        if len(args) != 2:
            raise ValueError("REF 函数需要 2 个参数: REF(X, N)")
        series = self._evaluate(args[0])
        n = int(self._get_scalar(args[1]))
        if n < 0:
            raise ValueError(f"REF 偏移量不能为负数，当前值: {n}")
        return series.shift(n)

    def _func_hhv(self, args: List[ASTNode]) -> pd.Series:
        """HHV(X, N): N 周期内 X 的最高值"""
        if len(args) != 2:
            raise ValueError("HHV 函数需要 2 个参数: HHV(X, N)")
        series = self._evaluate(args[0])
        period = int(self._get_scalar(args[1]))
        if period <= 0:
            raise ValueError(f"HHV 周期必须为正整数，当前值: {period}")
        return series.rolling(window=period, min_periods=1).max()

    def _func_llv(self, args: List[ASTNode]) -> pd.Series:
        """LLV(X, N): N 周期内 X 的最低值"""
        if len(args) != 2:
            raise ValueError("LLV 函数需要 2 个参数: LLV(X, N)")
        series = self._evaluate(args[0])
        period = int(self._get_scalar(args[1]))
        if period <= 0:
            raise ValueError(f"LLV 周期必须为正整数，当前值: {period}")
        return series.rolling(window=period, min_periods=1).min()

    def _func_cross(self, args: List[ASTNode]) -> pd.Series:
        """CROSS(A, B): A 上穿 B（A 从下方穿越 B 到上方）"""
        if len(args) != 2:
            raise ValueError("CROSS 函数需要 2 个参数: CROSS(A, B)")
        series_a = self._evaluate(args[0])
        series_b = self._evaluate(args[1])
        # 当前 A > B 且上一周期 A <= B
        cross = (series_a > series_b) & (series_a.shift(1) <= series_b.shift(1))
        return cross.astype(float)

    def _func_barslast(self, args: List[ASTNode]) -> pd.Series:
        """BARSLAST(X): 上次 X 条件成立到当前的周期数"""
        if len(args) != 1:
            raise ValueError("BARSLAST 函数需要 1 个参数: BARSLAST(X)")
        condition = self._evaluate(args[0]) != 0

        result = np.zeros(len(condition))
        count = np.nan  # 初始为 NaN 表示从未满足过条件

        for i in range(len(condition)):
            if condition.iloc[i]:
                count = 0
            elif not np.isnan(count):
                count += 1
            result[i] = count

        return pd.Series(result, index=self.df.index)

    def _func_count(self, args: List[ASTNode]) -> pd.Series:
        """COUNT(X, N): N 周期内 X 为真的次数"""
        if len(args) != 2:
            raise ValueError("COUNT 函数需要 2 个参数: COUNT(X, N)")
        condition = (self._evaluate(args[0]) != 0).astype(float)
        period = int(self._get_scalar(args[1]))
        if period <= 0:
            raise ValueError(f"COUNT 周期必须为正整数，当前值: {period}")
        return condition.rolling(window=period, min_periods=1).sum()

    def _func_every(self, args: List[ASTNode]) -> pd.Series:
        """EVERY(X, N): N 周期内 X 是否一直为真"""
        if len(args) != 2:
            raise ValueError("EVERY 函数需要 2 个参数: EVERY(X, N)")
        condition = (self._evaluate(args[0]) != 0).astype(float)
        period = int(self._get_scalar(args[1]))
        if period <= 0:
            raise ValueError(f"EVERY 周期必须为正整数，当前值: {period}")
        rolling_sum = condition.rolling(window=period, min_periods=period).sum()
        return (rolling_sum == period).astype(float)

    def _func_exist(self, args: List[ASTNode]) -> pd.Series:
        """EXIST(X, N): N 周期内 X 是否至少有一次为真"""
        if len(args) != 2:
            raise ValueError("EXIST 函数需要 2 个参数: EXIST(X, N)")
        condition = (self._evaluate(args[0]) != 0).astype(float)
        period = int(self._get_scalar(args[1]))
        if period <= 0:
            raise ValueError(f"EXIST 周期必须为正整数，当前值: {period}")
        rolling_sum = condition.rolling(window=period, min_periods=1).sum()
        return (rolling_sum > 0).astype(float)

    def _get_scalar(self, node: ASTNode) -> float:
        """
        从 AST 节点中提取标量值

        用于函数的周期参数等需要标量的场景。

        Args:
            node: AST 节点

        Returns:
            标量浮点值

        Raises:
            ValueError: 节点无法转为标量
        """
        if isinstance(node, NumberNode):
            return node.value

        # 如果是表达式，尝试计算后取最后一个值
        series = self._evaluate(node)
        if len(series) == 0:
            raise ValueError("无法从空 Series 中提取标量值")
        return float(series.iloc[-1])


# ============================================================
# 公式解析器主入口
# ============================================================

class TdxParser:
    """
    通达信公式解析器主类

    整合词法分析、语法解析和执行计算的完整流程。

    使用示例:
        parser = TdxParser()

        # 单行公式
        result = parser.execute_formula("MA(CLOSE, 20)", df)

        # 多行公式（带赋值）
        formula = '''
        MA5 := MA(CLOSE, 5);
        MA10 := MA(CLOSE, 10);
        CROSS(MA5, MA10)
        '''
        results = parser.execute_formula(formula, df)
    """

    def __init__(self):
        """初始化解析器"""
        self._tokenizer = Tokenizer()

    def execute_formula(
        self,
        formula: str,
        df: pd.DataFrame
    ) -> Dict[str, pd.Series]:
        """
        执行通达信公式计算

        完整流程: 词法分析 -> 语法解析 -> AST 求值

        Args:
            formula: 通达信公式字符串
            df: 包含 OHLCV 数据的 DataFrame

        Returns:
            计算结果字典，键为变量名或自动生成的输出名，值为 Series

        Raises:
            ValueError: 公式语法错误或执行错误
        """
        if not formula or not formula.strip():
            raise ValueError("公式不能为空")

        if df is None or df.empty:
            raise ValueError("数据 DataFrame 不能为空")

        try:
            # 第一步: 词法分析
            tokens = self._tokenizer.tokenize(formula.strip())
            logger.debug(f"词法分析完成，Token 数量: {len(tokens)}")

            # 第二步: 语法解析
            parser = Parser(tokens)
            statements = parser.parse()
            logger.debug(f"语法解析完成，语句数量: {len(statements)}")

            # 第三步: AST 求值
            evaluator = Evaluator(df)
            results = evaluator.evaluate_statements(statements)
            logger.info(f"公式执行完成，输出变量: {list(results.keys())}")

            return results

        except ValueError:
            raise
        except Exception as e:
            logger.error(f"公式执行异常: {formula[:100]}...，错误: {str(e)}")
            raise ValueError(f"公式执行失败: {str(e)}") from e

    def validate_formula(self, formula: str) -> Tuple[bool, Optional[str]]:
        """
        校验公式语法（不执行计算）

        Args:
            formula: 通达信公式字符串

        Returns:
            (是否合法, 错误信息) 元组，合法时错误信息为 None
        """
        try:
            tokens = self._tokenizer.tokenize(formula.strip())
            parser = Parser(tokens)
            parser.parse()
            return True, None
        except ValueError as e:
            return False, str(e)
        except Exception as e:
            return False, f"校验异常: {str(e)}"
