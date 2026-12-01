from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

CENT = Decimal("0.01")
ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")


def money(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Inputs:
    price: Decimal
    fx: Decimal
    sale: Decimal
    domestic: Decimal
    freight: Decimal
    insurance: Decimal
    service: Decimal
    other: Decimal
    payment_pct: Decimal
    duty_pct: Decimal
    icms_pct: Decimal
    sale_pct: Decimal
    sale_fixed: Decimal
    target_pct: Decimal
    min_profit: Decimal = ZERO


@dataclass(frozen=True)
class Scenario:
    customs: Decimal
    duty: Decimal
    icms: Decimal
    payment: Decimal
    landed: Decimal
    net_sale: Decimal
    profit: Decimal
    margin: Decimal
    max_price: Decimal | None


def calculate(inputs):
    def cost(price):
        goods = money(price * inputs.fx)
        customs = goods + inputs.domestic + inputs.freight + inputs.insurance
        duty = money(customs * inputs.duty_pct / HUNDRED)
        icms = money((customs + duty) * inputs.icms_pct / (HUNDRED - inputs.icms_pct))
        payment = money((customs + inputs.service) * inputs.payment_pct / HUNDRED)
        return customs, duty, icms, payment, customs + duty + icms + payment + inputs.service + inputs.other

    customs, duty, icms, payment, landed = cost(inputs.price)
    net_sale = inputs.sale - money(inputs.sale * inputs.sale_pct / HUNDRED) - inputs.sale_fixed
    profit = net_sale - landed
    needed_profit = max(inputs.min_profit, inputs.sale * inputs.target_pct / HUNDRED)
    budget = net_sale - needed_profit
    maximum = None
    if budget >= cost(ZERO)[-1]:
        # Find the last whole cent that still meets both targets after BRL rounding.
        low = 0
        high = int(((budget + CENT) / inputs.fx * HUNDRED).to_integral_value(rounding=ROUND_DOWN)) + 1
        while low + 1 < high:
            middle = (low + high) // 2
            if cost(Decimal(middle) * CENT)[-1] <= budget:
                low = middle
            else:
                high = middle
        maximum = Decimal(low) * CENT
    return Scenario(customs, duty, icms, payment, landed, net_sale, profit, profit / inputs.sale * HUNDRED, maximum)
