import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    DiningTable,
    DiningTableSession,
    DiningTableSessionHistory,
    DiningTableStatusHistory,
    User,
)


def open_table_session_record(
    db: Session,
    table: DiningTable,
    user: User,
    *,
    party_size: int,
    customer_name: str | None = None,
    customer_phone: str | None = None,
) -> DiningTableSession:
    if not table.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Table is inactive")
    if party_size > table.capacity:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Party size exceeds table capacity")
    if table.status not in {"available", "reserved"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Table is not available for a session")
    active_session = db.scalar(
        select(DiningTableSession.id).where(
            DiningTableSession.table_id == table.id,
            DiningTableSession.closed_at.is_(None),
        ).limit(1)
    )
    if active_session is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Table already has an active session")

    table_session = DiningTableSession(
        id=uuid.uuid4(),
        table_id=table.id,
        customer_name=customer_name.strip() if customer_name else None,
        customer_phone=customer_phone.strip() if customer_phone else None,
        party_size=party_size,
        opened_by=user.id,
    )
    db.add(table_session)
    db.flush()

    previous_status = table.status
    table.status = "occupied"
    db.add(
        DiningTableStatusHistory(
            table_id=table.id,
            session_id=table_session.id,
            from_status=previous_status,
            to_status="occupied",
            reason="Table session opened",
            changed_by=user.id,
        )
    )
    db.add(
        DiningTableSessionHistory(
            session_id=table_session.id,
            action="opened",
            to_table_id=table.id,
            actor_id=user.id,
            details={"party_size": party_size},
        )
    )
    db.add(
        AuditLog(
            restaurant_id=user.restaurant_id,
            actor_id=user.id,
            action="tables.session.opened",
            entity_type="dining_table_session",
            entity_id=table_session.id,
            details={"table_id": str(table.id), "party_size": party_size},
        )
    )
    return table_session
