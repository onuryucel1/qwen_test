import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app import models, schemas

router = APIRouter(prefix="/api/tickets", tags=["Tickets"])


@router.post("", response_model=schemas.TicketOut, status_code=status.HTTP_201_CREATED,
             summary="Save a finalized support ticket with collected answers")
def create_ticket(payload: schemas.TicketCreate, db: Session = Depends(get_db)):
    """
    Directly create a finalized support ticket with a set of collected answers.
    This endpoint is for cases where you have already collected answers externally
    and simply want to persist them as a ticket.
    """
    category = db.get(models.Category, payload.category_id)
    if not category:
        raise HTTPException(status_code=404, detail="Category not found.")

    ticket = models.Ticket(
        category_id=payload.category_id,
        status="open",
        answers_json=json.dumps(payload.answers, ensure_ascii=False),
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return ticket


@router.get("", response_model=list[schemas.TicketSummary])
def list_tickets(db: Session = Depends(get_db)):
    return db.query(models.Ticket).order_by(models.Ticket.created_at.desc()).all()


@router.get("/{ticket_id}", response_model=schemas.TicketOut)
def get_ticket(ticket_id: int, db: Session = Depends(get_db)):
    ticket = db.get(models.Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    return ticket

