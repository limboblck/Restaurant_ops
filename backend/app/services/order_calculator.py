from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable


CENT = Decimal("0.01")
ZERO = Decimal("0")
HUNDRED = Decimal("100")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class OrderLineAmounts:
    subtotal: Decimal
    item_discount: Decimal


@dataclass(frozen=True)
class OrderTotals:
    subtotal: Decimal
    item_discount_total: Decimal
    order_discount: Decimal
    service_charge_rate: Decimal
    service_charge: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    delivery_fee: Decimal
    grand_total: Decimal


def calculate_order_totals(
    lines: Iterable[OrderLineAmounts],
    *,
    order_discount: Decimal,
    service_charge_rate: Decimal,
    tax_rate: Decimal,
    delivery_fee: Decimal,
) -> OrderTotals:
    line_values = tuple(lines)
    subtotal = money(sum((line.subtotal for line in line_values), ZERO))
    item_discount_total = money(sum((line.item_discount for line in line_values), ZERO))
    available_for_order_discount = subtotal - item_discount_total
    if available_for_order_discount < ZERO:
        raise ValueError("Item discounts cannot exceed the order subtotal")
    if order_discount < ZERO or order_discount > available_for_order_discount:
        raise ValueError("Order discount cannot exceed the discounted subtotal")
    if not ZERO <= service_charge_rate <= HUNDRED or not ZERO <= tax_rate <= HUNDRED:
        raise ValueError("Tax and service-charge rates must be between 0 and 100")
    if delivery_fee < ZERO:
        raise ValueError("Delivery fee cannot be negative")

    order_discount = money(order_discount)
    delivery_fee = money(delivery_fee)
    discounted_subtotal = subtotal - item_discount_total - order_discount
    service_charge = money(discounted_subtotal * service_charge_rate / HUNDRED)
    tax_amount = money((discounted_subtotal + service_charge) * tax_rate / HUNDRED)
    grand_total = money(discounted_subtotal + service_charge + tax_amount + delivery_fee)

    return OrderTotals(
        subtotal=subtotal,
        item_discount_total=item_discount_total,
        order_discount=order_discount,
        service_charge_rate=service_charge_rate,
        service_charge=service_charge,
        tax_rate=tax_rate,
        tax_amount=tax_amount,
        delivery_fee=delivery_fee,
        grand_total=grand_total,
    )
