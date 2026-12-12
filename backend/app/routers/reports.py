import calendar
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.dependencies import require_permission
from app.models import (
    Branch,
    OrderItem,
    OrderPayment,
    RestaurantOrder,
    User,
)
from app.schemas import (
    SalesBreakdownPoint,
    SalesPaymentMethodSummary,
    SalesPeriodType,
    SalesReportOut,
    SalesTopItemSummary,
)
from app.services.order_calculator import money

router = APIRouter(prefix="/api/reports", tags=["Reports"])

VIENTIANE_TZ = ZoneInfo("Asia/Vientiane")
ZERO = Decimal("0.00")


def ensure_branch_access(db: Session, user: User, branch_id: uuid.UUID) -> Branch:
    query = select(Branch).where(
        Branch.id == branch_id,
        Branch.restaurant_id == user.restaurant_id,
    )
    allowed_ids = {assignment.branch_id for assignment in user.user_branches}
    if allowed_ids:
        query = query.where(Branch.id.in_(allowed_ids))
    branch = db.scalar(query)
    if branch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    return branch


def get_period_range(
    period: SalesPeriodType,
    target_date: str | None,
) -> tuple[datetime, datetime, str]:
    now_local = datetime.now(VIENTIANE_TZ)

    if period == SalesPeriodType.DAILY:
        if target_date:
            try:
                year, month, day = map(int, target_date.split("-"))
                start_local = datetime(year, month, day, 0, 0, 0, tzinfo=VIENTIANE_TZ)
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Invalid daily date format. Expected YYYY-MM-DD",
                ) from exc
        else:
            start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
        end_local = start_local + timedelta(days=1)
        label = start_local.strftime("%Y-%m-%d")

    elif period == SalesPeriodType.MONTHLY:
        if target_date:
            try:
                parts = target_date.split("-")
                year, month = int(parts[0]), int(parts[1])
                start_local = datetime(year, month, 1, 0, 0, 0, tzinfo=VIENTIANE_TZ)
            except (ValueError, IndexError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Invalid monthly date format. Expected YYYY-MM",
                ) from exc
        else:
            start_local = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        days_in_month = calendar.monthrange(start_local.year, start_local.month)[1]
        end_local = start_local + timedelta(days=days_in_month)
        label = start_local.strftime("%Y-%m")

    else:  # YEARLY
        if target_date:
            try:
                year = int(target_date.split("-")[0])
                start_local = datetime(year, 1, 1, 0, 0, 0, tzinfo=VIENTIANE_TZ)
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Invalid yearly date format. Expected YYYY",
                ) from exc
        else:
            start_local = now_local.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        end_local = datetime(start_local.year + 1, 1, 1, 0, 0, 0, tzinfo=VIENTIANE_TZ)
        label = start_local.strftime("%Y")

    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc), label


@router.get("/sales", response_model=SalesReportOut)
def get_sales_report(
    branch_id: uuid.UUID,
    period: SalesPeriodType = Query(default=SalesPeriodType.DAILY),
    date: str | None = Query(default=None, description="YYYY-MM-DD, YYYY-MM, or YYYY"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    ensure_branch_access(db, current_user, branch_id)
    start_utc, end_utc, date_label = get_period_range(period, date)

    payment_rows = db.execute(
        select(OrderPayment, RestaurantOrder)
        .join(RestaurantOrder, OrderPayment.order_id == RestaurantOrder.id)
        .options(selectinload(RestaurantOrder.items))
        .where(
            RestaurantOrder.branch_id == branch_id,
            RestaurantOrder.payment_status == "paid",
            RestaurantOrder.status != "cancelled",
            OrderPayment.paid_at >= start_utc,
            OrderPayment.paid_at < end_utc,
        )
        .order_by(OrderPayment.paid_at.asc())
    ).all()

    seen_orders: dict[uuid.UUID, RestaurantOrder] = {}
    payment_method_map: dict[str, dict] = {}
    trend_buckets: dict[str, dict] = {}

    if period == SalesPeriodType.DAILY:
        for h in range(24):
            key = f"{h:02d}:00"
            trend_buckets[key] = {"order_count": 0, "total_sales": ZERO}
    elif period == SalesPeriodType.MONTHLY:
        year, month = map(int, date_label.split("-"))
        days_in_month = calendar.monthrange(year, month)[1]
        for d in range(1, days_in_month + 1):
            key = f"{d:02d}"
            trend_buckets[key] = {"order_count": 0, "total_sales": ZERO}
    else:
        for m in range(1, 13):
            key = f"{m:02d}"
            trend_buckets[key] = {"order_count": 0, "total_sales": ZERO}

    for payment, order in payment_rows:
        paid_local = payment.paid_at.astimezone(VIENTIANE_TZ)
        if period == SalesPeriodType.DAILY:
            bucket_key = f"{paid_local.hour:02d}:00"
        elif period == SalesPeriodType.MONTHLY:
            bucket_key = f"{paid_local.day:02d}"
        else:
            bucket_key = f"{paid_local.month:02d}"

        pm_entry = payment_method_map.setdefault(
            payment.payment_method,
            {"count": 0, "total_amount": ZERO},
        )
        pm_entry["count"] += 1
        pm_entry["total_amount"] = money(pm_entry["total_amount"] + payment.amount_due)

        if order.id not in seen_orders:
            seen_orders[order.id] = order
            if bucket_key in trend_buckets:
                trend_buckets[bucket_key]["order_count"] += 1
                trend_buckets[bucket_key]["total_sales"] = money(
                    trend_buckets[bucket_key]["total_sales"] + order.grand_total
                )

    orders_list = list(seen_orders.values())
    total_orders = len(orders_list)
    gross_sales = money(sum((o.subtotal for o in orders_list), ZERO))
    total_discount = money(sum((o.item_discount_total + o.order_discount for o in orders_list), ZERO))
    total_service_charge = money(sum((o.service_charge for o in orders_list), ZERO))
    total_tax = money(sum((o.tax_amount for o in orders_list), ZERO))
    total_delivery_fee = money(sum((o.delivery_fee for o in orders_list), ZERO))
    net_sales = money(sum((o.grand_total for o in orders_list), ZERO))
    average_order_value = money(net_sales / total_orders) if total_orders > 0 else ZERO

    by_order_type: dict[str, Decimal] = {
        "dine_in": ZERO,
        "takeaway": ZERO,
        "delivery": ZERO,
    }
    top_items_map: dict[uuid.UUID, dict] = {}

    for order in orders_list:
        by_order_type[order.order_type] = money(
            by_order_type.get(order.order_type, ZERO) + order.grand_total
        )
        for item in order.items:
            if not item.is_active:
                continue
            item_entry = top_items_map.setdefault(
                item.menu_item_id,
                {
                    "menu_item_id": item.menu_item_id,
                    "name_lo": item.name_lo_snapshot,
                    "name_en": item.name_en_snapshot,
                    "quantity_sold": 0,
                    "total_revenue": ZERO,
                },
            )
            item_entry["quantity_sold"] += item.quantity
            net_line = max(ZERO, item.line_subtotal - item.item_discount_amount)
            item_entry["total_revenue"] = money(item_entry["total_revenue"] + net_line)

    top_items = sorted(
        top_items_map.values(),
        key=lambda x: (x["quantity_sold"], x["total_revenue"]),
        reverse=True,
    )[:10]

    return SalesReportOut(
        period=period,
        date_label=date_label,
        total_orders=total_orders,
        gross_sales=gross_sales,
        total_discount=total_discount,
        total_service_charge=total_service_charge,
        total_tax=total_tax,
        total_delivery_fee=total_delivery_fee,
        net_sales=net_sales,
        average_order_value=average_order_value,
        by_payment_method=[
            SalesPaymentMethodSummary(
                payment_method=method,
                count=data["count"],
                total_amount=data["total_amount"],
            )
            for method, data in payment_method_map.items()
        ],
        by_order_type=by_order_type,
        trend=[
            SalesBreakdownPoint(
                label=k,
                order_count=v["order_count"],
                total_sales=v["total_sales"],
            )
            for k, v in trend_buckets.items()
        ],
        top_items=[SalesTopItemSummary(**entry) for entry in top_items],
    )