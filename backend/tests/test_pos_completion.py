import uuid

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import DiningTableSession, OrderBill, PrinterJob
from test_orders import client, create_order, create_pos_context, login_headers, order_payload


def test_split_and_merge_order_bills():
    headers = login_headers()
    context = create_pos_context(headers)
    order_response = create_order(context)
    assert order_response.status_code == 201, order_response.text
    order = order_response.json()
    order_item = order["items"][0]

    split = client.post(
        f"/api/pos/orders/{order['id']}/bills/split",
        headers=headers,
        json={
            "bills": [
                [{"order_item_id": order_item["id"], "quantity": 1}],
                [{"order_item_id": order_item["id"], "quantity": 0}],
            ]
        },
    )
    assert split.status_code == 422

    split_item = client.post(
        "/api/orders",
        headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
        json={
            "branch_id": context["branch"]["id"],
            "order_type": "takeaway",
            "items": [
                {
                    "menu_item_id": context["item"]["id"],
                    "quantity": 2,
                    "modifier_options": [
                        {"modifier_option_id": context["modifier"]["id"], "quantity": 1},
                    ],
                },
            ],
        },
    )
    assert split_item.status_code == 201, split_item.text
    split_order = split_item.json()
    split_line = split_order["items"][0]

    split = client.post(
        f"/api/pos/orders/{split_order['id']}/bills/split",
        headers=headers,
        json={
            "bills": [
                [{"order_item_id": split_line["id"], "quantity": 1}],
                [{"order_item_id": split_line["id"], "quantity": 1}],
            ]
        },
    )
    assert split.status_code == 200, split.text
    bills = split.json()["bills"]
    assert len(bills) == 2

    merged = client.post(
        f"/api/pos/orders/{split_order['id']}/bills/merge",
        headers=headers,
        json={
            "target_bill_id": bills[0]["id"],
            "source_bill_ids": [bills[1]["id"]],
        },
    )
    assert merged.status_code == 200, merged.text
    assert float(merged.json()["total"]) == 21000.0


def test_merge_table_sessions_moves_orders_and_history():
    headers = login_headers()
    context = create_pos_context(headers)
    table_a, table_b = context["tables"]

    order_a = create_order(
        context,
        order_payload(context, "dine_in", table_id=table_a["id"], party_size=2),
    )
    assert order_a.status_code == 201, order_a.text
    order_b = create_order(
        context,
        order_payload(context, "dine_in", table_id=table_b["id"], party_size=2),
    )
    assert order_b.status_code == 201, order_b.text
    session_a = order_a.json()["table_session_id"]
    session_b = order_b.json()["table_session_id"]

    merged = client.post(
        f"/api/table-sessions/{session_a}/merge",
        headers=headers,
        json={"target_session_id": session_b},
    )
    assert merged.status_code == 200, merged.text
    assert merged.json()["id"] == session_b

    moved = client.get(f"/api/orders/{order_a.json()['id']}", headers=headers)
    assert moved.status_code == 200
    assert moved.json()["table_session_id"] == session_b

    with SessionLocal() as db:
        source = db.get(DiningTableSession, uuid.UUID(session_a))
        assert source is not None
        assert source.closed_at is not None


def test_card_payment_intent_confirmation_and_receipt_payload():
    headers = login_headers()
    context = create_pos_context(headers)
    order_response = create_order(context)
    assert order_response.status_code == 201, order_response.text
    order = order_response.json()

    intent_key = f"card-{uuid.uuid4().hex}"
    intent = client.post(
        f"/api/pos/orders/{order['id']}/payment-intents",
        headers={**headers, "Idempotency-Key": intent_key},
        json={
            "payment_method": "CARD",
            "amount_due": order["grand_total"],
            "reference_no": "CARD-TEST-001",
        },
    )
    assert intent.status_code == 200, intent.text
    attempt = intent.json()

    confirmed = client.post(
        f"/api/pos/orders/{order['id']}/payment-intents/{attempt['id']}/confirm",
        headers=headers,
        json={"reference_no": "CARD-TEST-001", "close_table_session": False},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["payment_method"] == "CARD"

    repeated = client.post(
        f"/api/pos/orders/{order['id']}/payment-intents/{attempt['id']}/confirm",
        headers=headers,
        json={"reference_no": "CARD-TEST-001", "close_table_session": False},
    )
    assert repeated.status_code == 200
    assert repeated.json()["id"] == confirmed.json()["id"]

    receipt = client.post(
        f"/api/pos/orders/{order['id']}/receipts",
        headers=headers,
    )
    assert receipt.status_code == 200, receipt.text
    assert receipt.json()["order_number"] == order["order_number"]
    assert receipt.json()["payment"]["method"] == "CARD"

    with SessionLocal() as db:
        job_count = db.scalar(
            select(func.count(PrinterJob.id)).where(
                PrinterJob.entity_id == uuid.UUID(confirmed.json()["id"])
            )
        )
        assert job_count == 1
