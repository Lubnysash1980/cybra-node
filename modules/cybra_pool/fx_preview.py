"""CYBRA Pool only. Offline price previews with no Ledger, custody or execution access."""
import re


def compare_quotes(source, amount, target, providers, *, now):
    """Synthetic only. Ratio in target minor units per source minor unit.
    Fees in target minor units. No account identifiers leave the book.
    """
    if (not isinstance(source, str) or not re.fullmatch("[A-Z]{3}", source)
            or type(amount) is not int or not 0 < amount <= 2**63-1 or target == source or not isinstance(target, str)
            or not re.fullmatch("[A-Z]{3}", target) or type(now) is not int or now < 0):
        raise ValueError("invalid preview")
    results = []
    seen = set()
    for provider in providers:
        name = provider.name
        if not isinstance(name, str) or not re.fullmatch(r"TEST-[A-Za-z0-9._-]{1,70}", name):
            raise ValueError("fixture provider required")
        if name in seen:
            raise ValueError("duplicate provider")
        seen.add(name)
        quote = provider.preview(source, target, amount)
        if (quote["source"], quote["target"], quote["amount"]) != (source, target, amount):
            raise ValueError("wrong quote")
        num, den, fee, expiry = (quote[k] for k in ("num", "den", "fee", "expiry"))
        if (any(type(x) is not int or not 0 <= x <= 2**63-1
                for x in (quote["amount"], num, den, fee, expiry))
                or not num or not den or expiry <= now):
            raise ValueError("invalid or stale quote")
        net = amount * num // den - fee
        if not 0 < net <= 2**63-1:
            raise ValueError("invalid net")
        results.append(dict(provider=name, source=source, target=target, amount=amount,
                            num=num, den=den, fee=fee, net=net, expiry=expiry))
    return sorted(results, key=lambda item: (-item["net"], item["provider"]))
