import calendar
import uuid
from datetime import date as Date, datetime, time, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fpdf import FPDF
from fpdf.enums import WrapMode, XPos, YPos
from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, aliased, selectinload

from app.config import settings
from app.database import get_db
from app.dependencies import require_permission
from app.models import (
    Branch,
    CashShift,
    IdempotencyRecord,
    MenuCategory,
    MenuItem,
    OrderItem,
    OrderPayment,
    OrderStatusHistory,
    Refund,
    RestaurantOrder,
    User,
)
from app.schemas import (
    ProfitLossReportOut,
    ReportCashierOption,
    ReportCategoryOption,
    ReportMenuItemOption,
    SalesBreakdownPoint,
    SalesCashierSummary,
    SalesCashShiftSummary,
    SalesPaymentMethodSummary,
    SalesPeriodType,
    SalesRefundSummary,
    SalesReportOptionsOut,
    SalesReportOut,
    SalesTopItemSummary,
)
from app.services.order_calculator import money

router = APIRouter(prefix="/api/reports", tags=["Reports"])

VIENTIANE_TZ = ZoneInfo("Asia/Vientiane")
ZERO = Decimal("0.00")
PAYMENT_METHODS = {"CASH", "QR_TRANSFER", "CARD"}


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

    try:
        if period == SalesPeriodType.DAILY:
            day = Date.fromisoformat(target_date) if target_date else now_local.date()
            start_local = datetime.combine(day, time.min, tzinfo=VIENTIANE_TZ)
            end_local = start_local + timedelta(days=1)
            label = day.isoformat()
        elif period == SalesPeriodType.WEEKLY:
            day = Date.fromisoformat(target_date) if target_date else now_local.date()
            week_start = day - timedelta(days=day.weekday())
            start_local = datetime.combine(week_start, time.min, tzinfo=VIENTIANE_TZ)
            end_local = start_local + timedelta(days=7)
            label = f"{week_start.isoformat()} to {(week_start + timedelta(days=6)).isoformat()}"
        elif period == SalesPeriodType.MONTHLY:
            if target_date:
                parts = target_date.split("-")
                if len(parts) != 2:
                    raise ValueError
                year, month = int(parts[0]), int(parts[1])
                start_local = datetime(year, month, 1, tzinfo=VIENTIANE_TZ)
            else:
                start_local = now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            days_in_month = calendar.monthrange(start_local.year, start_local.month)[1]
            end_local = start_local + timedelta(days=days_in_month)
            label = start_local.strftime("%Y-%m")
        else:
            if target_date:
                if len(target_date) != 4:
                    raise ValueError
                year = int(target_date)
                start_local = datetime(year, 1, 1, tzinfo=VIENTIANE_TZ)
            else:
                start_local = now_local.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
            end_local = datetime(start_local.year + 1, 1, 1, tzinfo=VIENTIANE_TZ)
            label = start_local.strftime("%Y")
    except (ValueError, OverflowError) as exc:
        expected = {
            SalesPeriodType.DAILY: "YYYY-MM-DD",
            SalesPeriodType.WEEKLY: "YYYY-MM-DD",
            SalesPeriodType.MONTHLY: "YYYY-MM",
            SalesPeriodType.YEARLY: "YYYY",
        }[period]
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid date format for {period.value}. Expected {expected}",
        ) from exc

    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc), label


def _aware_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _line_net(item: OrderItem) -> Decimal:
    return max(ZERO, Decimal(str(item.line_subtotal)) - Decimal(str(item.item_discount_amount)))


def _selected_share(
    active_items: list[OrderItem],
    selected_items: list[OrderItem],
    item_filter_applied: bool,
) -> Decimal:
    if not item_filter_applied:
        return Decimal("1")
    total_weight = sum((_line_net(item) for item in active_items), ZERO)
    selected_weight = sum((_line_net(item) for item in selected_items), ZERO)
    if total_weight > ZERO:
        return min(Decimal("1"), selected_weight / total_weight)
    if active_items:
        return Decimal(len(selected_items)) / Decimal(len(active_items))
    return ZERO


def _scaled(value: Decimal, share: Decimal) -> Decimal:
    return money(Decimal(str(value)) * share)


def _menu_filter_ids(
    db: Session,
    user: User,
    menu_item_id: uuid.UUID | None,
    category_id: uuid.UUID | None,
) -> set[uuid.UUID] | None:
    if category_id is not None:
        category_exists = db.scalar(
            select(MenuCategory.id).where(
                MenuCategory.id == category_id,
                MenuCategory.restaurant_id == user.restaurant_id,
            )
        )
        if category_exists is None:
            raise HTTPException(status_code=404, detail="Menu category not found")

    if menu_item_id is not None:
        item_query = select(MenuItem.id).where(
            MenuItem.id == menu_item_id,
            MenuItem.restaurant_id == user.restaurant_id,
        )
        if category_id is not None:
            item_query = item_query.where(MenuItem.category_id == category_id)
        if db.scalar(item_query) is None:
            raise HTTPException(status_code=404, detail="Menu item not found in the selected category")
        return {menu_item_id}

    if category_id is None:
        return None

    return set(
        db.scalars(
            select(MenuItem.id).where(
                MenuItem.restaurant_id == user.restaurant_id,
                MenuItem.category_id == category_id,
            )
        ).all()
    )


def _trend_buckets(
    period: SalesPeriodType,
    date_label: str,
) -> dict[str, dict[str, int | Decimal]]:
    buckets: dict[str, dict[str, int | Decimal]] = {}
    if period == SalesPeriodType.DAILY:
        labels = [f"{hour:02d}:00" for hour in range(24)]
    elif period == SalesPeriodType.WEEKLY:
        week_start = Date.fromisoformat(date_label[:10])
        labels = [(week_start + timedelta(days=offset)).isoformat() for offset in range(7)]
    elif period == SalesPeriodType.MONTHLY:
        year, month = map(int, date_label.split("-"))
        labels = [f"{day:02d}" for day in range(1, calendar.monthrange(year, month)[1] + 1)]
    else:
        labels = [f"{month:02d}" for month in range(1, 13)]
    for label in labels:
        buckets[label] = {"order_count": 0, "total_sales": ZERO}
    return buckets


def build_sales_report(
    db: Session,
    current_user: User,
    branch_id: uuid.UUID,
    period: SalesPeriodType,
    target_date: str | None,
    cashier_id: uuid.UUID | None = None,
    payment_method: str | None = None,
    menu_item_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
) -> SalesReportOut:
    ensure_branch_access(db, current_user, branch_id)
    start_utc, end_utc, date_label = get_period_range(period, target_date)
    selected_menu_ids = _menu_filter_ids(db, current_user, menu_item_id, category_id)
    item_filter_applied = menu_item_id is not None or category_id is not None

    if cashier_id is not None:
        cashier = db.scalar(
            select(User.id).where(
                User.id == cashier_id,
                User.restaurant_id == current_user.restaurant_id,
            )
        )
        if cashier is None:
            raise HTTPException(status_code=404, detail="Cashier not found")
    if payment_method is not None:
        payment_method = payment_method.strip().upper()
        if payment_method not in PAYMENT_METHODS:
            raise HTTPException(status_code=422, detail="Unsupported payment method")

    payment_query = (
        select(OrderPayment, RestaurantOrder, User)
        .join(RestaurantOrder, OrderPayment.order_id == RestaurantOrder.id)
        .join(User, OrderPayment.paid_by == User.id)
        .options(selectinload(RestaurantOrder.items))
        .where(
            RestaurantOrder.branch_id == branch_id,
            RestaurantOrder.status != "cancelled",
            User.restaurant_id == current_user.restaurant_id,
            OrderPayment.paid_at >= start_utc,
            OrderPayment.paid_at < end_utc,
        )
        .order_by(OrderPayment.paid_at.asc())
    )
    if cashier_id is not None:
        payment_query = payment_query.where(OrderPayment.paid_by == cashier_id)
    if payment_method is not None:
        payment_query = payment_query.where(OrderPayment.payment_method == payment_method)

    payment_rows = db.execute(payment_query).all()
    all_order_rows: dict[uuid.UUID, tuple[RestaurantOrder, list[OrderItem]]] = {}
    payment_rows_by_order: dict[uuid.UUID, list[tuple[OrderPayment, User]]] = {}
    for payment, order, cashier in payment_rows:
        active_items = [item for item in order.items if item.is_active]
        if item_filter_applied and not any(
            item.menu_item_id in (selected_menu_ids or set()) for item in active_items
        ):
            continue
        all_order_rows[order.id] = (order, active_items)
        payment_rows_by_order.setdefault(order.id, []).append((payment, cashier))

    total_orders = len(all_order_rows)
    gross_sales = ZERO
    total_discount = ZERO
    total_service_charge = ZERO
    total_tax = ZERO
    total_delivery_fee = ZERO
    net_sales = ZERO
    by_order_type = {"dine_in": ZERO, "takeaway": ZERO, "delivery": ZERO}
    trend_buckets = _trend_buckets(period, date_label)
    top_items_map: dict[uuid.UUID, dict] = {}
    payment_method_map: dict[str, dict[str, Decimal | int]] = {}
    cashier_map: dict[uuid.UUID, dict] = {}

    for order_id, (order, active_items) in all_order_rows.items():
        selected_items = (
            [item for item in active_items if item.menu_item_id in (selected_menu_ids or set())]
            if item_filter_applied
            else active_items
        )
        share = _selected_share(active_items, selected_items, item_filter_applied)
        order_gross = _scaled(order.subtotal, share)
        order_discount = _scaled(order.item_discount_total + order.order_discount, share)
        order_service = _scaled(order.service_charge, share)
        order_tax = _scaled(order.tax_amount, share)
        order_delivery = _scaled(order.delivery_fee, share)
        order_net = _scaled(order.grand_total, share)
        gross_sales += order_gross
        total_discount += order_discount
        total_service_charge += order_service
        total_tax += order_tax
        total_delivery_fee += order_delivery
        net_sales += order_net
        by_order_type[order.order_type] = money(by_order_type.get(order.order_type, ZERO) + order_net)

        first_payment = min(
            payment_rows_by_order[order_id],
            key=lambda row: _aware_utc(row[0].paid_at),
        )[0]
        paid_local = _aware_utc(first_payment.paid_at).astimezone(VIENTIANE_TZ)
        if period == SalesPeriodType.DAILY:
            bucket_key = f"{paid_local.hour:02d}:00"
        elif period == SalesPeriodType.WEEKLY:
            bucket_key = paid_local.date().isoformat()
        elif period == SalesPeriodType.MONTHLY:
            bucket_key = f"{paid_local.day:02d}"
        else:
            bucket_key = f"{paid_local.month:02d}"
        if bucket_key in trend_buckets:
            trend_buckets[bucket_key]["order_count"] += 1
            trend_buckets[bucket_key]["total_sales"] = money(
                Decimal(str(trend_buckets[bucket_key]["total_sales"])) + order_net
            )

        for item in selected_items:
            entry = top_items_map.setdefault(
                item.menu_item_id,
                {
                    "menu_item_id": item.menu_item_id,
                    "name_lo": item.name_lo_snapshot,
                    "name_en": item.name_en_snapshot,
                    "quantity_sold": 0,
                    "total_revenue": ZERO,
                },
            )
            entry["quantity_sold"] += item.quantity
            entry["total_revenue"] = money(entry["total_revenue"] + _line_net(item))

        for payment, cashier in payment_rows_by_order[order_id]:
            payment_entry = payment_method_map.setdefault(
                payment.payment_method,
                {"count": 0, "total_amount": ZERO},
            )
            payment_entry["count"] += 1
            payment_entry["total_amount"] = money(
                Decimal(str(payment_entry["total_amount"])) + Decimal(str(payment.amount_due))
            )

            cashier_entry = cashier_map.setdefault(
                cashier.id,
                {
                    "cashier_id": cashier.id,
                    "cashier_name": cashier.full_name,
                    "payment_count": 0,
                    "orders": set(),
                    "total_amount": ZERO,
                },
            )
            cashier_entry["payment_count"] += 1
            cashier_entry["orders"].add(order_id)
            cashier_entry["total_amount"] = money(
                cashier_entry["total_amount"] + Decimal(str(payment.amount_due))
            )

    gross_sales = money(gross_sales)
    total_discount = money(total_discount)
    total_service_charge = money(total_service_charge)
    total_tax = money(total_tax)
    total_delivery_fee = money(total_delivery_fee)
    net_sales = money(net_sales)
    average_order_value = money(net_sales / total_orders) if total_orders else ZERO
    top_items = sorted(
        top_items_map.values(),
        key=lambda item: (item["quantity_sold"], item["total_revenue"]),
        reverse=True,
    )[:10]

    refund_rows = []
    if all_order_rows:
        refund_rows = db.scalars(
            select(Refund).where(
                Refund.branch_id == branch_id,
                Refund.restaurant_id == current_user.restaurant_id,
                Refund.order_id.in_(all_order_rows.keys()),
                Refund.status == "completed",
                Refund.refunded_at >= start_utc,
                Refund.refunded_at < end_utc,
            )
        ).all()

    opened_user = aliased(User)
    closed_user = aliased(User)
    shift_query = (
        select(CashShift, opened_user.full_name, closed_user.full_name)
        .join(
            opened_user,
            and_(
                CashShift.opened_by == opened_user.id,
                opened_user.restaurant_id == current_user.restaurant_id,
            ),
        )
        .outerjoin(
            closed_user,
            and_(
                CashShift.closed_by == closed_user.id,
                closed_user.restaurant_id == current_user.restaurant_id,
            ),
        )
        .where(
            CashShift.branch_id == branch_id,
            CashShift.opened_at < end_utc,
            or_(CashShift.closed_at.is_(None), CashShift.closed_at >= start_utc),
        )
        .order_by(CashShift.opened_at.asc())
    )
    if cashier_id is not None:
        shift_query = shift_query.where(
            or_(CashShift.opened_by == cashier_id, CashShift.closed_by == cashier_id)
        )
    cash_shifts = [
        SalesCashShiftSummary(
            shift_id=shift.id,
            shift_number=shift.shift_number,
            status=shift.status,
            opened_by_name=opened_name,
            closed_by_name=closed_name,
            opened_at=shift.opened_at,
            closed_at=shift.closed_at,
            opening_cash=shift.opening_cash,
            expected_cash=shift.expected_cash,
            counted_cash=shift.counted_cash,
            variance_cash=shift.variance_cash,
        )
        for shift, opened_name, closed_name in db.execute(shift_query).all()
    ]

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
            SalesPaymentMethodSummary(payment_method=method, **data)
            for method, data in sorted(payment_method_map.items())
        ],
        by_order_type=by_order_type,
        trend=[
            SalesBreakdownPoint(
                label=key,
                order_count=int(value["order_count"]),
                total_sales=Decimal(str(value["total_sales"])),
            )
            for key, value in trend_buckets.items()
        ],
        top_items=[SalesTopItemSummary(**entry) for entry in top_items],
        by_cashier=[
            SalesCashierSummary(
                cashier_id=value["cashier_id"],
                cashier_name=value["cashier_name"],
                payment_count=value["payment_count"],
                order_count=len(value["orders"]),
                total_amount=value["total_amount"],
            )
            for value in sorted(cashier_map.values(), key=lambda row: row["cashier_name"].casefold())
        ],
        refund_summary=SalesRefundSummary(
            count=len(refund_rows),
            total_amount=money(sum((refund.amount for refund in refund_rows), ZERO)),
        ),
        cash_shifts=cash_shifts,
    )


def build_profit_loss_report(
    db: Session,
    current_user: User,
    branch_id: uuid.UUID,
    period: SalesPeriodType,
    target_date: str | None,
) -> ProfitLossReportOut:
    ensure_branch_access(db, current_user, branch_id)
    start_utc, end_utc, date_label = get_period_range(period, target_date)
    paid_orders = db.scalars(
        select(RestaurantOrder)
        .join(OrderPayment, OrderPayment.order_id == RestaurantOrder.id)
        .where(
            RestaurantOrder.branch_id == branch_id,
            RestaurantOrder.status != "cancelled",
            OrderPayment.paid_at >= start_utc,
            OrderPayment.paid_at < end_utc,
        )
        .distinct()
    ).all()
    gross_sales = money(sum((order.subtotal for order in paid_orders), ZERO))
    discounts = money(
        sum((order.item_discount_total + order.order_discount for order in paid_orders), ZERO)
    )
    service_charge = money(sum((order.service_charge for order in paid_orders), ZERO))
    delivery_fee = money(sum((order.delivery_fee for order in paid_orders), ZERO))
    tax_collected = money(sum((order.tax_amount for order in paid_orders), ZERO))

    refund_rows = db.execute(
        select(Refund, RestaurantOrder)
        .join(RestaurantOrder, Refund.order_id == RestaurantOrder.id)
        .where(
            Refund.branch_id == branch_id,
            Refund.restaurant_id == current_user.restaurant_id,
            Refund.status == "completed",
            Refund.refunded_at >= start_utc,
            Refund.refunded_at < end_utc,
        )
    ).all()
    refunds = money(sum((refund.amount for refund, _ in refund_rows), ZERO))
    refunded_tax = ZERO
    tax_by_order: dict[uuid.UUID, Decimal] = {}
    for refund, order in refund_rows:
        order_total = Decimal(str(order.grand_total))
        order_tax = Decimal(str(order.tax_amount))
        if order_total <= ZERO or order_tax <= ZERO:
            continue
        already_allocated = tax_by_order.get(order.id, ZERO)
        estimated_tax = money(Decimal(str(refund.amount)) * order_tax / order_total)
        tax_refund = min(estimated_tax, max(ZERO, order_tax - already_allocated))
        tax_by_order[order.id] = money(already_allocated + tax_refund)
        refunded_tax += tax_refund
    refunded_tax = money(refunded_tax)
    recognized_revenue = money(
        gross_sales
        - discounts
        + service_charge
        + delivery_fee
        - (refunds - refunded_tax)
    )

    consumption_rows = db.execute(
        select(IdempotencyRecord)
        .join(
            RestaurantOrder,
            IdempotencyRecord.result_entity_id == RestaurantOrder.id,
        )
        .where(
            IdempotencyRecord.scope == "stock-deduction",
            IdempotencyRecord.created_at >= start_utc,
            IdempotencyRecord.created_at < end_utc,
            RestaurantOrder.branch_id == branch_id,
        )
    ).scalars().all()
    cost_of_goods_sold = ZERO
    unpriced_ingredient_count = 0
    snapshot_order_ids: set[uuid.UUID] = set()
    for record in consumption_rows:
        if record.result_entity_id is not None:
            snapshot_order_ids.add(record.result_entity_id)
        for deduction in (record.response_snapshot or {}).get("deductions", []):
            total_cost = deduction.get("total_cost")
            if total_cost is None:
                unit_cost = deduction.get("unit_cost")
                quantity = deduction.get("quantity")
                if unit_cost is not None and quantity is not None:
                    total_cost = str(
                        (Decimal(str(unit_cost)) * Decimal(str(quantity))).quantize(Decimal("0.01"))
                    )
            if total_cost is None:
                unpriced_ingredient_count += 1
            else:
                cost_of_goods_sold += Decimal(str(total_cost))
    cost_of_goods_sold = money(cost_of_goods_sold)

    completed_order_ids = set(
        db.scalars(
            select(OrderStatusHistory.order_id)
            .join(RestaurantOrder, OrderStatusHistory.order_id == RestaurantOrder.id)
            .where(
                RestaurantOrder.branch_id == branch_id,
                OrderStatusHistory.to_status == "completed",
                OrderStatusHistory.created_at >= start_utc,
                OrderStatusHistory.created_at < end_utc,
            )
            .distinct()
        ).all()
    )
    orders_missing_stock_snapshot = len(completed_order_ids - snapshot_order_ids)
    return ProfitLossReportOut(
        period=period,
        date_label=date_label,
        paid_order_count=len(paid_orders),
        gross_sales=gross_sales,
        discounts=discounts,
        refunds=refunds,
        refunded_tax=refunded_tax,
        service_charge=service_charge,
        delivery_fee=delivery_fee,
        tax_collected=tax_collected,
        recognized_revenue=recognized_revenue,
        cost_of_goods_sold=cost_of_goods_sold,
        gross_profit=money(recognized_revenue - cost_of_goods_sold),
        unpriced_ingredient_count=unpriced_ingredient_count,
        orders_missing_stock_snapshot=orders_missing_stock_snapshot,
        cogs_complete=unpriced_ingredient_count == 0 and orders_missing_stock_snapshot == 0,
    )


@router.get("/options", response_model=SalesReportOptionsOut)
def get_sales_report_options(
    branch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    ensure_branch_access(db, current_user, branch_id)
    cashiers = db.execute(
        select(User.id, User.full_name)
        .join(OrderPayment, OrderPayment.paid_by == User.id)
        .join(RestaurantOrder, OrderPayment.order_id == RestaurantOrder.id)
        .where(
            RestaurantOrder.branch_id == branch_id,
            User.restaurant_id == current_user.restaurant_id,
        )
        .distinct()
        .order_by(User.full_name)
    ).all()
    categories = db.execute(
        select(MenuCategory.id, MenuCategory.name_lo, MenuCategory.name_en)
        .where(MenuCategory.restaurant_id == current_user.restaurant_id, MenuCategory.is_active.is_(True))
        .order_by(MenuCategory.sort_order, MenuCategory.name_en)
    ).all()
    items = db.execute(
        select(MenuItem.id, MenuItem.category_id, MenuItem.name_lo, MenuItem.name_en)
        .where(MenuItem.restaurant_id == current_user.restaurant_id, MenuItem.is_available.is_(True))
        .order_by(MenuItem.name_en)
    ).all()
    return SalesReportOptionsOut(
        cashiers=[ReportCashierOption(id=row.id, name=row.full_name) for row in cashiers],
        categories=[
            ReportCategoryOption(id=row.id, name_lo=row.name_lo, name_en=row.name_en)
            for row in categories
        ],
        menu_items=[
            ReportMenuItemOption(
                id=row.id,
                category_id=row.category_id,
                name_lo=row.name_lo,
                name_en=row.name_en,
            )
            for row in items
        ],
    )


@router.get("/sales", response_model=SalesReportOut)
def get_sales_report(
    branch_id: uuid.UUID,
    period: SalesPeriodType = Query(default=SalesPeriodType.DAILY),
    date: str | None = Query(default=None, description="YYYY-MM-DD, YYYY-MM, or YYYY"),
    cashier_id: uuid.UUID | None = Query(default=None),
    payment_method: str | None = Query(default=None),
    menu_item_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    return build_sales_report(
        db,
        current_user,
        branch_id,
        period,
        date,
        cashier_id,
        payment_method,
        menu_item_id,
        category_id,
    )


@router.get("/profit-loss", response_model=ProfitLossReportOut)
def get_profit_loss_report(
    branch_id: uuid.UUID,
    period: SalesPeriodType = Query(default=SalesPeriodType.DAILY),
    date: str | None = Query(default=None, description="YYYY-MM-DD, YYYY-MM, or YYYY"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    return build_profit_loss_report(db, current_user, branch_id, period, date)


def _xlsx_response(workbook: Workbook, filename: str) -> Response:
    output = BytesIO()
    workbook.save(output)
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _style_sheet(sheet) -> None:
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for column in sheet.columns:
        width = min(max(len(str(cell.value or "")) for cell in column) + 2, 48)
        sheet.column_dimensions[column[0].column_letter].width = max(width, 12)
    sheet.freeze_panes = "A2"


def _sales_workbook(report: SalesReportOut) -> Workbook:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Sales"
    sheet.append(["ລາຍງານຍອດຂາຍ", report.date_label])
    sheet.append(["ຈຳນວນບິນ", report.total_orders])
    sheet.append(["ຍອດຂາຍລວມ", report.gross_sales])
    sheet.append(["ສ່ວນຫຼຸດ", report.total_discount])
    sheet.append(["ຄ່າບໍລິການ", report.total_service_charge])
    sheet.append(["ພາສີ", report.total_tax])
    sheet.append(["ຄ່າຈັດສົ່ງ", report.total_delivery_fee])
    sheet.append(["ຍອດຂາຍສຸດທິ", report.net_sales])
    sheet.append(["ຄືນເງິນ", report.refund_summary.total_amount])
    sheet.append([])
    sheet.append(["ຊ່ອງທາງຊຳລະ", "ຈຳນວນຄັ້ງ", "ຈຳນວນເງິນ"])
    for row in report.by_payment_method:
        sheet.append([row.payment_method, row.count, row.total_amount])
    sheet.append([])
    sheet.append(["ພະນັກງານ", "ຈຳນວນການຊຳລະ", "ຈຳນວນບິນ", "ຈຳນວນເງິນ"])
    for row in report.by_cashier:
        sheet.append([row.cashier_name, row.payment_count, row.order_count, row.total_amount])
    sheet.append([])
    sheet.append(["ລາຍການເມນູ", "ຈຳນວນຂາຍ", "ຍອດລາຍການ"])
    for row in report.top_items:
        sheet.append([row.name_lo, row.quantity_sold, row.total_revenue])
    sheet.append([])
    sheet.append(["ກະເງິນ", "ສະຖານະ", "ເປີດໂດຍ", "ປິດໂດຍ", "ເງິນຄາດໝາຍ", "ເງິນນັບໄດ້", "ຜິດດ່ຽງ"])
    for row in report.cash_shifts:
        sheet.append(
            [
                row.shift_number,
                row.status,
                row.opened_by_name,
                row.closed_by_name or "",
                row.expected_cash,
                row.counted_cash,
                row.variance_cash,
            ]
        )
    _style_sheet(sheet)
    return workbook


def _profit_loss_workbook(report: ProfitLossReportOut) -> Workbook:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Profit and Loss"
    rows = [
        ["ລາຍງານກຳໄລຂາດທຶນ", report.date_label],
        ["ຈຳນວນບິນທີ່ຊຳລະ", report.paid_order_count],
        ["ຍອດຂາຍລວມ", report.gross_sales],
        ["ສ່ວນຫຼຸດ / ປັບຫຼຸດ", report.discounts],
        ["ຄືນເງິນ", report.refunds],
        ["ພາສີຄືນເງິນ (ປັນສ່ວນ)", report.refunded_tax],
        ["ຄ່າບໍລິການ", report.service_charge],
        ["ຄ່າຈັດສົ່ງ", report.delivery_fee],
        ["ພາສີທີ່ເກັບ", report.tax_collected],
        ["ລາຍຮັບຮັບຮູ້", report.recognized_revenue],
        ["ຕົ້ນທຶນວັດຖຸດິບ", report.cost_of_goods_sold],
        ["ກຳໄລຂັ້ນຕົ້ນ", report.gross_profit],
        ["ລາຍການວັດຖຸດິບທີ່ຂາດລາຄາ", report.unpriced_ingredient_count],
        ["ອໍເດີທີ່ຂາດປະຫວັດຫັກສະຕັອກ", report.orders_missing_stock_snapshot],
        ["ຂໍ້ມູນຕົ້ນທຶນຄົບຖ້ວນ", "ແມ່ນ" if report.cogs_complete else "ບໍ່"],
    ]
    for row in rows:
        sheet.append(row)
    _style_sheet(sheet)
    return workbook


def _pdf_response(title: str, rows: list[str], filename: str) -> Response:
    if not settings.report_font_path:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PDF export requires REPORT_FONT_PATH to point to a Lao-capable TrueType font",
        )
    font_path = Path(settings.report_font_path).expanduser()
    if not font_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Configured REPORT_FONT_PATH does not point to a readable font file",
        )

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.add_font("LaoReport", fname=str(font_path))
    pdf.set_font("LaoReport", size=15)
    pdf.set_text_shaping(True)
    pdf.multi_cell(
        w=0,
        h=10,
        text=title,
        wrapmode=WrapMode.CHAR,
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )
    pdf.ln(2)
    pdf.set_font("LaoReport", size=11)
    for row in rows:
        pdf.multi_cell(
            w=0,
            h=8,
            text=row,
            wrapmode=WrapMode.CHAR,
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
    return Response(
        content=bytes(pdf.output()),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _sales_pdf_rows(report: SalesReportOut) -> list[str]:
    rows = [
        f"ວັນທີ: {report.date_label}",
        f"ຈຳນວນບິນ: {report.total_orders}",
        f"ຍອດຂາຍລວມ: {report.gross_sales} LAK",
        f"ສ່ວນຫຼຸດ: {report.total_discount} LAK",
        f"ຄ່າບໍລິການ: {report.total_service_charge} LAK",
        f"ພາສີ: {report.total_tax} LAK",
        f"ຄ່າຈັດສົ່ງ: {report.total_delivery_fee} LAK",
        f"ຍອດຂາຍສຸດທິ: {report.net_sales} LAK",
        f"ຄືນເງິນ: {report.refund_summary.total_amount} LAK ({report.refund_summary.count})",
        "ຊ່ອງທາງຊຳລະ:",
    ]
    rows.extend(f"{item.payment_method}: {item.total_amount} LAK ({item.count})" for item in report.by_payment_method)
    rows.append("ພະນັກງານຮັບເງິນ:")
    rows.extend(
        f"{item.cashier_name}: {item.total_amount} LAK ({item.order_count} ບິນ)"
        for item in report.by_cashier
    )
    rows.append("ກະເງິນ:")
    rows.extend(
        f"{shift.shift_number} | {shift.status} | {shift.opened_by_name} | "
        f"{shift.expected_cash if shift.expected_cash is not None else '-'} LAK"
        for shift in report.cash_shifts
    )
    return rows


def _profit_loss_pdf_rows(report: ProfitLossReportOut) -> list[str]:
    return [
        f"ວັນທີ: {report.date_label}",
        f"ຈຳນວນບິນທີ່ຊຳລະ: {report.paid_order_count}",
        f"ຍອດຂາຍລວມ: {report.gross_sales} LAK",
        f"ສ່ວນຫຼຸດ / ປັບຫຼຸດ: {report.discounts} LAK",
        f"ຄືນເງິນ: {report.refunds} LAK",
        f"ພາສີຄືນເງິນ (ປັນສ່ວນ): {report.refunded_tax} LAK",
        f"ຄ່າບໍລິການ: {report.service_charge} LAK",
        f"ຄ່າຈັດສົ່ງ: {report.delivery_fee} LAK",
        f"ພາສີທີ່ເກັບ (ບໍ່ນັບເປັນລາຍຮັບ): {report.tax_collected} LAK",
        f"ລາຍຮັບຮັບຮູ້: {report.recognized_revenue} LAK",
        f"ຕົ້ນທຶນວັດຖຸດິບ: {report.cost_of_goods_sold} LAK",
        f"ກຳໄລຂັ້ນຕົ້ນ: {report.gross_profit} LAK",
        f"ຂໍ້ມູນຕົ້ນທຶນຄົບຖ້ວນ: {'ແມ່ນ' if report.cogs_complete else 'ບໍ່'}",
        f"ວັດຖຸດິບຂາດລາຄາ: {report.unpriced_ingredient_count}",
        f"ອໍເດີຂາດປະຫວັດສະຕັອກ: {report.orders_missing_stock_snapshot}",
    ]


def _export_basename(branch_id: uuid.UUID, period: SalesPeriodType, target_date: str | None) -> str:
    _, _, date_label = get_period_range(period, target_date)
    safe_label = date_label.replace(" ", "_")
    return f"{branch_id}_{period.value}_{safe_label}"


@router.get("/sales/export.xlsx")
def export_sales_xlsx(
    branch_id: uuid.UUID,
    period: SalesPeriodType = Query(default=SalesPeriodType.DAILY),
    date: str | None = Query(default=None),
    cashier_id: uuid.UUID | None = Query(default=None),
    payment_method: str | None = Query(default=None),
    menu_item_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    report = build_sales_report(
        db, current_user, branch_id, period, date, cashier_id, payment_method, menu_item_id, category_id
    )
    return _xlsx_response(_sales_workbook(report), f"sales_{_export_basename(branch_id, period, date)}.xlsx")


@router.get("/sales/export.pdf")
def export_sales_pdf(
    branch_id: uuid.UUID,
    period: SalesPeriodType = Query(default=SalesPeriodType.DAILY),
    date: str | None = Query(default=None),
    cashier_id: uuid.UUID | None = Query(default=None),
    payment_method: str | None = Query(default=None),
    menu_item_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    report = build_sales_report(
        db, current_user, branch_id, period, date, cashier_id, payment_method, menu_item_id, category_id
    )
    return _pdf_response(
        "ລາຍງານຍອດຂາຍ",
        _sales_pdf_rows(report),
        f"sales_{_export_basename(branch_id, period, date)}.pdf",
    )


@router.get("/profit-loss/export.xlsx")
def export_profit_loss_xlsx(
    branch_id: uuid.UUID,
    period: SalesPeriodType = Query(default=SalesPeriodType.DAILY),
    date: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    report = build_profit_loss_report(db, current_user, branch_id, period, date)
    return _xlsx_response(
        _profit_loss_workbook(report),
        f"profit_loss_{_export_basename(branch_id, period, date)}.xlsx",
    )


@router.get("/profit-loss/export.pdf")
def export_profit_loss_pdf(
    branch_id: uuid.UUID,
    period: SalesPeriodType = Query(default=SalesPeriodType.DAILY),
    date: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("orders.view")),
):
    report = build_profit_loss_report(db, current_user, branch_id, period, date)
    return _pdf_response(
        "ລາຍງານກຳໄລຂາດທຶນ",
        _profit_loss_pdf_rows(report),
        f"profit_loss_{_export_basename(branch_id, period, date)}.pdf",
    )
