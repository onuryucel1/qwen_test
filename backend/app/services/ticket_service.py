import json

from sqlalchemy.orm import Session

from app import models


def create_ticket(
    db: Session,
    category_id: int,
    answers: dict[str, str],
    messages: list[dict],   # [{"role": ..., "content": ...}, ...]
) -> models.Ticket:
    """
    Persist a completed support ticket with all chat messages.

    Args:
        db: DB session.
        category_id: ID of the category this ticket belongs to.
        answers: Final map of {question_text: answer}.
        messages: Full conversation history.

    Returns:
        The created Ticket ORM object.
    """
    ticket = models.Ticket(
        category_id=category_id,
        status="open",
        answers_json=json.dumps(answers, ensure_ascii=False),
    )
    db.add(ticket)
    db.flush()  # populate ticket.id

    for msg in messages:
        chat_msg = models.ChatMessage(
            ticket_id=ticket.id,
            role=msg["role"],
            content=msg["content"],
        )
        db.add(chat_msg)

    db.commit()
    db.refresh(ticket)
    return ticket
