import datetime as dt

import pytest

from energylab.contracts import contract_code, front_months, future_expiry, option_expiry, parse_contract
from energylab.instruments import Leg, Trade


def test_codes_roundtrip():
    assert contract_code("CL", 2027, 3) == "CLH27"
    assert parse_contract("clh27") == ("CL", 2027, 3)


def test_cl_expiry_rule():
    # CLF27 (Jan 2027): 25 Dec 2026 is a Friday -> 3 business days before = 22 Dec 2026
    assert future_expiry("CL", 2027, 1) == dt.date(2026, 12, 22)
    assert option_expiry("CL", 2027, 1) == dt.date(2026, 12, 21)


def test_front_months_skip_expired():
    fm = front_months("CL", dt.date(2026, 12, 24), 3)
    assert fm == [(2027, 2), (2027, 3), (2027, 4)]


def test_leg_validation():
    with pytest.raises(ValueError):
        Leg(kind="call", contract="CLH27", quantity=1)
    with pytest.raises(ValueError):
        Leg(kind="future", contract="CLH27", quantity=1, strike=80)
    with pytest.raises(ValueError):
        Leg(kind="future", contract="XXH27", quantity=1)
    t = Trade(legs=[Leg(kind="call", contract="clh27", quantity=1, strike=80),
                    Leg(kind="call", contract="CLH27", quantity=-1, strike=85)])
    assert t.contracts == ["CLH27"] and t.legs[0].multiplier == 1000
