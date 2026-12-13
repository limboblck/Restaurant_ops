from datetime import datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo
import uuid

from openpyxl import load_workbook

from app.database import SessionLocal
from app.models import Branch
from app.routers import reports
from test_orders import client, create_order, create_pos_context, login_headers


def test_sales_and_profit_loss_reports_filters_refunds_shifts_and_exports(monkeypatch):
    headers = login_headers()
    context = create_pos_context(headers)
    with SessionLocal() as db:
        branch = db.get(Branch, uuid.UUID(context["branch"]["id"]))
        assert branch is not None
        branch.tax_rate = Decimal("10")
        db.commit()

    ingredient = client.post(
        "/api/recipes/ingredients",
        headers=headers,
        json={
            "branch_id": context["branch"]["id"],
            "sku": f"RPT-{uuid.uuid4().hex[:8]}",
            "name_lo": "ວັດຖຸດິບລາຍງານ",
            "name_en": "Reporting ingredient",
            "unit": "kg",
            "current_stock": "1",
            "reorder_level": "0",
            "cost_per_unit": "12000",
        },
    )
    assert ingredient.status_code == 200, ingredient.text
    recipe = client.post(
        "/api/recipes",
        headers=headers,
        json={
            "branch_id": context["branch"]["id"],
            "menu_item_id": context["item"]["id"],
            "name_lo": "ສູດລາຍງານ",
            "yield_quantity": "1",
            "items": [
                {
                    "ingredient_id": ingredient.json()["id"],
                    "quantity": "0.250",
                    "unit_cost": "12000",
                    "waste_percentage": "0",
                }
            ],
        },
    )
    assert recipe.status_code == 200, recipe.text

    order_response = create_order(context)
    assert order_response.status_code == 201, order_response.text
    order = order_response.json()

    payment = client.post(
        f"/api/orders/{order['id']}/pay",
        headers=headers,
        json={
            "payment_method": "CARD",
            "amount_received": order["grand_total"],
            "reference_no": f"report-{uuid.uuid4().hex[:8]}",
        },
    )
    assert payment.status_code == 201, payment.text

    refund = client.post(
        f"/api/refunds/orders/{order['id']}",
        headers={**headers, "Idempotency-Key": f"report-refund-{uuid.uuid4().hex}"},
        json={"amount": "1000", "reason": "Reporting test", "items": []},
    )
    assert refund.status_code == 200, refund.text

    shift = client.post(
        "/api/cash/shifts/open",
        headers=headers,
        json={
            "branch_id": context["branch"]["id"],
            "opening_cash": "20000",
            "opening_note": "Reporting test",
        },
    )
    assert shift.status_code == 200, shift.text

    target_date = datetime.now(ZoneInfo("Asia/Vientiane")).date().isoformat()
    base_params = {
        "branch_id": context["branch"]["id"],
        "period": "daily",
        "date": target_date,
    }
    sales = client.get("/api/reports/sales", headers=headers, params=base_params)
    assert sales.status_code == 200, sales.text
    sales_body = sales.json()
    assert sales_body["total_orders"] == 1
    assert sales_body["net_sales"] == "11550.00"
    assert sales_body["refund_summary"] == {"count": 1, "total_amount": "1000.00"}
    assert len(sales_body["by_cashier"]) == 1
    assert sales_body["by_cashier"][0]["total_amount"] == "11550.00"
    assert sales_body["cash_shifts"][0]["shift_id"] == shift.json()["id"]

    filtered = client.get(
        "/api/reports/sales",
        headers=headers,
        params={
            **base_params,
            "payment_method": "CARD",
            "cashier_id": sales_body["by_cashier"][0]["cashier_id"],
            "category_id": context["category"]["id"],
            "menu_item_id": context["item"]["id"],
        },
    )
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["total_orders"] == 1
    assert filtered.json()["top_items"][0]["menu_item_id"] == context["item"]["id"]

    weekly = client.get(
        "/api/reports/sales",
        headers=headers,
        params={**base_params, "period": "weekly"},
    )
    assert weekly.status_code == 200, weekly.text
    assert weekly.json()["period"] == "weekly"
    assert len(weekly.json()["trend"]) == 7

    profit_loss = client.get(
        "/api/reports/profit-loss",
        headers=headers,
        params=base_params,
    )
    assert profit_loss.status_code == 200, profit_loss.text
    pnl = profit_loss.json()
    assert pnl["gross_sales"] == "10500.00"
    assert pnl["refunds"] == "1000.00"
    assert pnl["refunded_tax"] == "90.91"
    assert pnl["tax_collected"] == "1050.00"
    assert pnl["recognized_revenue"] == "9590.91"
    assert pnl["cost_of_goods_sold"] == "3000.00"
    assert pnl["gross_profit"] == "6590.91"
    assert pnl["cogs_complete"] is True

    spreadsheet = client.get(
        "/api/reports/sales/export.xlsx",
        headers=headers,
        params=base_params,
    )
    assert spreadsheet.status_code == 200, spreadsheet.text
    assert "spreadsheetml" in spreadsheet.headers["content-type"]
    workbook = load_workbook(filename=BytesIO(spreadsheet.content), read_only=True)
    assert workbook["Sales"]["A1"].value == "ລາຍງານຍອດຂາຍ"
    workbook.close()

    pnl_spreadsheet = client.get(
        "/api/reports/profit-loss/export.xlsx",
        headers=headers,
        params=base_params,
    )
    assert pnl_spreadsheet.status_code == 200, pnl_spreadsheet.text
    pnl_workbook = load_workbook(filename=BytesIO(pnl_spreadsheet.content), read_only=True)
    assert pnl_workbook["Profit and Loss"]["A1"].value == "ລາຍງານກຳໄລຂາດທຶນ"
    pnl_workbook.close()

    pdf = client.get("/api/reports/sales/export.pdf", headers=headers, params=base_params)
    if reports.settings.report_font_path and Path(reports.settings.report_font_path).is_file():
        assert pdf.status_code == 200, pdf.text
        assert pdf.content.startswith(b"%PDF")
        pnl_pdf = client.get(
            "/api/reports/profit-loss/export.pdf",
            headers=headers,
            params=base_params,
        )
        assert pnl_pdf.status_code == 200, pnl_pdf.text
        assert pnl_pdf.content.startswith(b"%PDF")
    else:
        assert pdf.status_code == 503

    monkeypatch.setattr(reports.settings, "report_font_path", None)
    missing_font = client.get("/api/reports/sales/export.pdf", headers=headers, params=base_params)
    assert missing_font.status_code == 503
    assert "REPORT_FONT_PATH" in missing_font.json()["detail"]
