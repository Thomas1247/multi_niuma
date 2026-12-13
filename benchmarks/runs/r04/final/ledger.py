"""按输入顺序执行精确到分、批内幂等的事务账本。"""

import re


_AMOUNT = re.compile(r"-?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)\Z")
_BASE = 1_000_000_000


def _parse_digits(digits):
    value = 0
    for offset in range(0, len(digits), 9):
        chunk = digits[offset:offset + 9]
        value = value * (10 ** len(chunk)) + int(chunk)
    return value


def _parse_cents(value, *, positive=False):
    if not isinstance(value, str):
        raise ValueError("金额必须是字符串")
    text = value.strip()
    if _AMOUNT.fullmatch(text) is None:
        raise ValueError("金额必须使用普通十进制记法")
    negative = text.startswith("-")
    if negative:
        text = text[1:]
    whole, separator, fraction = text.partition(".")
    if any(digit != "0" for digit in fraction[2:]):
        raise ValueError("金额必须能精确表示为分")
    cents = _parse_digits(whole) * 100 + int((fraction[:2] + "00")[:2])
    if negative and cents:
        raise ValueError("金额不能为负数")
    if positive and cents == 0:
        raise ValueError("转账金额必须严格为正")
    return cents


def _format_cents(cents):
    whole, fraction = divmod(cents, 100)
    chunks = []
    while whole:
        whole, chunk = divmod(whole, _BASE)
        chunks.append(chunk)
    if chunks:
        integer = str(chunks[-1]) + "".join(
            f"{chunk:09d}" for chunk in reversed(chunks[:-1])
        )
    else:
        integer = "0"
    return f"{integer}.{fraction:02d}"


def _nonempty_string(value):
    return isinstance(value, str) and len(value) > 0


def apply_batch(balances, transfers):
    """返回新的规范化余额；任何非法批次抛出 ValueError。"""
    if not isinstance(balances, dict) or not isinstance(transfers, list):
        raise ValueError("balances 必须是 dict，transfers 必须是 list")
    result = {}
    for account, balance in balances.items():
        if not _nonempty_string(account):
            raise ValueError("账户必须是非空字符串")
        result[account] = _parse_cents(balance)

    seen = {}
    for transfer in transfers:
        if not isinstance(transfer, dict):
            raise ValueError("每项转账必须是 dict")
        if any(field not in transfer for field in ("id", "from", "to", "amount")):
            raise ValueError("转账缺少必需字段")
        identifier = transfer["id"]
        source = transfer["from"]
        target = transfer["to"]
        if not all(_nonempty_string(value) for value in (identifier, source, target)):
            raise ValueError("转账 id 和账户必须是非空字符串")
        cents = _parse_cents(transfer["amount"], positive=True)
        if source not in result or target not in result:
            raise ValueError("转账账户不存在")
        content = (source, target, cents)
        if identifier in seen:
            if seen[identifier] != content:
                raise ValueError("相同 id 对应不同转账内容")
            continue
        if result[source] < cents:
            raise ValueError("余额不足")
        if source != target:
            result[source] -= cents
            result[target] += cents
        seen[identifier] = content
    return {account: _format_cents(cents) for account, cents in result.items()}

