"""按输入顺序执行事务批次，以整数分保持精确金额。"""

import re


_DECIMAL = re.compile(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")
_BASE = 1_000_000_000


def _amount_to_cents(value):
    if not isinstance(value, str):
        raise ValueError("金额必须是字符串")
    text = value.strip()
    if _DECIMAL.fullmatch(text) is None:
        raise ValueError("金额必须是非负十进制数，且不得使用符号或指数")
    whole, _, fraction = text.partition(".")
    if any(digit != "0" for digit in fraction[2:]):
        raise ValueError("金额必须能精确表示为分")
    digits = (whole or "0") + fraction[:2].ljust(2, "0")
    cents = 0
    # 分块转换避免受 Python 对单次整数文本转换位数的限制。
    for offset in range(0, len(digits), 9):
        chunk = digits[offset:offset + 9]
        cents = cents * (10 ** len(chunk)) + int(chunk)
    return cents


def _cents_to_amount(cents):
    whole, fraction = divmod(cents, 100)
    chunks = []
    while whole:
        whole, chunk = divmod(whole, _BASE)
        chunks.append(chunk)
    if chunks:
        text = str(chunks[-1])
        text += "".join(f"{chunk:09d}" for chunk in reversed(chunks[:-1]))
    else:
        text = "0"
    return f"{text}.{fraction:02d}"


def _nonempty_string(value):
    return isinstance(value, str) and value != ""


def apply_batch(balances, transfers):
    """返回批次执行后的新余额；任何非法输入均抛出 ValueError。"""
    if not isinstance(balances, dict) or not isinstance(transfers, list):
        raise ValueError("balances 必须是 dict，transfers 必须是 list")

    current = {}
    for account, amount in balances.items():
        if not _nonempty_string(account):
            raise ValueError("账户必须是非空字符串")
        current[account] = _amount_to_cents(amount)

    seen = {}
    for transfer in transfers:
        if not isinstance(transfer, dict):
            raise ValueError("每笔转账必须是 dict")
        try:
            identifier = transfer["id"]
            source = transfer["from"]
            target = transfer["to"]
            amount = transfer["amount"]
        except KeyError as error:
            raise ValueError("转账缺少必需字段") from error
        if not all(_nonempty_string(value) for value in (identifier, source, target)):
            raise ValueError("id 和账户必须是非空字符串")
        cents = _amount_to_cents(amount)
        if cents == 0:
            raise ValueError("转账金额必须严格为正")
        if source not in current or target not in current:
            raise ValueError("转账账户不存在")

        signature = (source, target, cents)
        if identifier in seen:
            if seen[identifier] != signature:
                raise ValueError("同一 id 的转账内容冲突")
            continue
        if current[source] < cents:
            raise ValueError("源账户余额不足")
        if source != target:
            current[source] -= cents
            current[target] += cents
        seen[identifier] = signature

    return {account: _cents_to_amount(amount) for account, amount in current.items()}
