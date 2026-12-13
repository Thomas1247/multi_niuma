"""Apply an ordered transfer batch without changing its input objects."""

import re


_DECIMAL = re.compile(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")
_BASE = 1_000_000_000


def _amount_in_cents(value: str, *, positive: bool = False) -> int:
    if not isinstance(value, str):
        raise ValueError("amount must be a string")
    text = value.strip()
    if _DECIMAL.fullmatch(text) is None:
        raise ValueError("amount must be a nonnegative decimal without an exponent")
    whole, _, fraction = text.partition(".")
    if any(digit != "0" for digit in fraction[2:]):
        raise ValueError("amount must be exactly representable in cents")

    # Bounded chunks avoid Python's limit on decimal string-to-integer conversion.
    units = 0
    for offset in range(0, len(whole), 9):
        chunk = whole[offset:offset + 9]
        units = units * (10 ** len(chunk)) + int(chunk)
    cents = units * 100 + int((fraction[:2] + "00")[:2])
    if positive and cents == 0:
        raise ValueError("transfer amount must be positive")
    return cents


def _format_cents(cents: int) -> str:
    units, fraction = divmod(cents, 100)
    chunks = []
    while units:
        units, chunk = divmod(units, _BASE)
        chunks.append(chunk)
    whole = (
        str(chunks[-1])
        + "".join(f"{chunk:09d}" for chunk in reversed(chunks[:-1]))
        if chunks else "0"
    )
    return f"{whole}.{fraction:02d}"


def _nonempty_string(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def apply_batch(balances: dict[str, str], transfers: list[dict]) -> dict[str, str]:
    if not isinstance(balances, dict) or not isinstance(transfers, list):
        raise ValueError("balances must be a dict and transfers must be a list")

    current = {}
    for account, balance in balances.items():
        if not _nonempty_string(account):
            raise ValueError("account must be a nonempty string")
        current[account] = _amount_in_cents(balance)

    seen = {}
    for transfer in transfers:
        if not isinstance(transfer, dict):
            raise ValueError("each transfer must be a dict")
        try:
            transfer_id = transfer["id"]
            source = transfer["from"]
            target = transfer["to"]
            amount = transfer["amount"]
        except KeyError as error:
            raise ValueError("transfer is missing a required field") from error

        if not all(_nonempty_string(value) for value in (transfer_id, source, target)):
            raise ValueError("id and accounts must be nonempty strings")
        cents = _amount_in_cents(amount, positive=True)
        content = (source, target, cents)
        if transfer_id in seen:
            if seen[transfer_id] != content:
                raise ValueError("transfer id has conflicting content")
            continue

        if source not in current or target not in current:
            raise ValueError("transfer account does not exist")
        if current[source] < cents:
            raise ValueError("insufficient balance")
        if source != target:
            current[source] -= cents
            current[target] += cents
        seen[transfer_id] = content

    return {account: _format_cents(balance) for account, balance in current.items()}
