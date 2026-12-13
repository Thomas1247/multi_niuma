import re


_AMOUNT = re.compile(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")
_CHUNK_DIGITS = 9
_CHUNK_BASE = 10 ** _CHUNK_DIGITS


def _nonempty_string(value, field):
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a nonempty string")
    return value


def _integer_from_digits(digits):
    # Small decimal chunks avoid Python's configurable whole-string digit limit.
    result = 0
    for start in range(0, len(digits), _CHUNK_DIGITS):
        chunk = digits[start:start + _CHUNK_DIGITS]
        result = result * (10 ** len(chunk)) + int(chunk)
    return result


def _parse_cents(value):
    if not isinstance(value, str):
        raise ValueError("amount must be a decimal string")
    text = value.strip()
    if _AMOUNT.fullmatch(text) is None:
        raise ValueError("amount must be a nonnegative plain decimal")
    whole, _, fraction = text.partition(".")
    if any(digit != "0" for digit in fraction[2:]):
        raise ValueError("amount must be an exact number of cents")
    return _integer_from_digits(whole or "0") * 100 + int((fraction[:2] + "00")[:2])


def _format_cents(cents):
    whole, fraction = divmod(cents, 100)
    chunks = []
    while whole:
        whole, remainder = divmod(whole, _CHUNK_BASE)
        chunks.append(remainder)
    if chunks:
        whole_text = str(chunks.pop()) + "".join(f"{chunk:09d}" for chunk in reversed(chunks))
    else:
        whole_text = "0"
    return f"{whole_text}.{fraction:02d}"


def apply_batch(balances, transfers):
    if not isinstance(balances, dict) or not isinstance(transfers, list):
        raise ValueError("balances must be a dict and transfers must be a list")

    current = {}
    for account, balance in balances.items():
        _nonempty_string(account, "account")
        current[account] = _parse_cents(balance)

    seen = {}
    for transfer in transfers:
        if not isinstance(transfer, dict):
            raise ValueError("each transfer must be a dict")
        if any(field not in transfer for field in ("id", "from", "to", "amount")):
            raise ValueError("transfer is missing a required field")
        identifier = _nonempty_string(transfer["id"], "id")
        source = _nonempty_string(transfer["from"], "from")
        destination = _nonempty_string(transfer["to"], "to")
        amount = _parse_cents(transfer["amount"])
        if amount == 0:
            raise ValueError("transfer amount must be positive")
        if source not in current or destination not in current:
            raise ValueError("transfer account does not exist")

        signature = (source, destination, amount)
        if identifier in seen:
            if seen[identifier] != signature:
                raise ValueError("transfer id has conflicting content")
            continue
        if current[source] < amount:
            raise ValueError("insufficient balance")
        if source != destination:
            current[source] -= amount
            current[destination] += amount
        seen[identifier] = signature

    return {account: _format_cents(balance) for account, balance in current.items()}
