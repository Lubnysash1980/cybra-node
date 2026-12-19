"""Offline UAH deal-hold projection. No I/O, provider calls or financial posting."""
from dataclasses import dataclass, replace
import re

_REF = re.compile(r"[A-Za-z0-9._:-]{1,100}")
_FINAL = {"captured", "reserve_released", "refunded", "not_paid"}


@dataclass(frozen=True)
class DealHold:
    order: str
    invoice: str
    amount_minor: int
    state: str = "awaiting_hold"
    revision: int = -1
    observation: tuple = ()
    capture_seen: bool = False

    def __post_init__(self):
        for value in (self.order, self.invoice):
            if not isinstance(value, str) or not _REF.fullmatch(value):
                raise ValueError("invalid fixture identity")
        if type(self.amount_minor) is not int or not 0 < self.amount_minor < 2**63:
            raise ValueError("invalid UAH amount")


def request(hold, action):
    """Record a synthetic intent; acceptance is not a confirmed bank outcome."""
    if action == "release" and hold.state == "held":
        return replace(hold, state="release_pending")
    if action == "cancel" and hold.state in {"held", "captured"}:
        return replace(hold, state="cancel_pending")
    raise ValueError("action not permitted in current state")


def observe(hold, *, order, invoice, amount_minor, currency, revision,
            status, refunded_minor=None):
    """Project a bound synthetic provider observation, never an HTTP acknowledgement."""
    if (order, invoice, currency) != (hold.order, hold.invoice, "UAH") or (
        type(amount_minor) is not int or amount_minor != hold.amount_minor
    ):
        raise ValueError("provider observation does not match deal")
    if type(revision) is not int or revision < 0:
        raise ValueError("invalid observation revision")
    if refunded_minor is not None and (type(refunded_minor) is not int or refunded_minor < 0):
        raise ValueError("invalid refund evidence")
    if status not in {"created", "processing", "hold", "success", "failure", "expired", "reversed"}:
        raise ValueError("unknown provider status")
    record = (status, refunded_minor)
    if revision < hold.revision:
        return hold
    if revision == hold.revision:
        if record != hold.observation:
            raise ValueError("conflicting provider observation")
        return hold
    old = hold.state
    if status == "reversed":
        if old != "cancel_pending":
            raise ValueError("unexpected reversal")
        if hold.capture_seen:
            if refunded_minor != hold.amount_minor:
                raise ValueError("full refund not confirmed")
            next_state = "refunded"
        else:
            if refunded_minor not in (None, 0):
                raise ValueError("unexpected refund for unsettled reserve")
            next_state = "reserve_released"
    elif status == "success":
        if old not in {"release_pending", "captured"}:
            raise ValueError("unexpected settlement; review required")
        next_state = "captured"
    elif status == "hold" and old in {"awaiting_hold", "held", "release_pending", "cancel_pending"}:
        next_state = "held" if old == "awaiting_hold" else old
    elif status in {"expired", "failure"} and old == "awaiting_hold":
        next_state = "not_paid"
    elif status in {"created", "processing"} and old not in _FINAL:
        next_state = old
    else:
        raise ValueError("inconsistent provider state; review required")
    return replace(hold, state=next_state, revision=revision, observation=record,
                   capture_seen=hold.capture_seen or next_state == "captured")
