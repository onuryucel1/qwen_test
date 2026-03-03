"""
Chat router — orchestrates the LLM conversation loop.

Session state is stored server-side in the DB (Ticket + ChatMessage rows),
making the Streamlit frontend completely stateless.

POST /api/chat/start   → create a draft Ticket, return opening message
POST /api/chat/message → append user msg, run LLM, update draft answers,
                         return reply; auto-finalize ticket when all answered
"""

import json
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app import models, schemas
from app.services import llm_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["Chat"])


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_pending_ticket(session_id: int, db: Session) -> models.Ticket:
    """Fetch a draft 'pending' ticket or raise an appropriate HTTP error."""
    ticket = db.get(models.Ticket, session_id)
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session {session_id} not found.",
        )
    if ticket.status == "open":
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This session is already completed. The ticket has been created.",
        )
    if ticket.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Session is in an unexpected state: '{ticket.status}'.",
        )
    return ticket


def _chat_history(ticket: models.Ticket) -> list[dict]:
    """Convert ChatMessage ORM rows → [{role, content}] for the LLM."""
    return [{"role": m.role, "content": m.content} for m in ticket.messages]


def _required_questions(ticket: models.Ticket) -> list[str]:
    return [q.question_text for q in ticket.category.questions]


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post(
    "/start",
    response_model=schemas.ChatStartResponse,
    summary="Start a new LLM chat session for a category",
)
def start_chat(payload: schemas.ChatStartRequest, db: Session = Depends(get_db)):
    """
    Creates a draft Ticket (status='pending') and returns the opening message.
    The opening message is deterministic — no model call is needed here.
    """
    category = db.get(models.Category, payload.category_id)
    if not category:
        raise HTTPException(status_code=404, detail="Category not found.")
    if not category.questions:
        raise HTTPException(
            status_code=422,
            detail="This category has no required questions configured. Please add questions via the Admin panel first.",
        )

    # Create a draft ticket to serve as the session container
    ticket = models.Ticket(
        category_id=category.id,
        status="pending",
        answers_json="{}",
    )
    db.add(ticket)
    db.flush()

    required_questions = [q.question_text for q in category.questions]
    opening = llm_service.get_opening_message(required_questions, category.name)

    db.add(models.ChatMessage(ticket_id=ticket.id, role="assistant", content=opening))
    db.commit()
    db.refresh(ticket)

    return schemas.ChatStartResponse(session_id=ticket.id, message=opening)


@router.post(
    "/message",
    response_model=schemas.ChatMessageResponse,
    summary="Send a user message and receive the LLM's response",
)
def send_message(payload: schemas.ChatMessageRequest, db: Session = Depends(get_db)):
    """
    State-Machine Pipeline (LLM as a Judge):
    1. Validate session is still active.
    2. Persist the user's message.
    3. Check current question based on index.
    4. Ask LLM to evaluate if the message answers the current question.
    5. If valid: save answer, increment index. 
        - If more questions exist: return next question.
        - If all answered: auto-finalize ticket.
    6. If invalid: return the LLM's specific clarification request.
    """
    if not payload.user_message or not payload.user_message.strip():
        raise HTTPException(status_code=422, detail="user_message cannot be empty.")

    ticket = _get_pending_ticket(payload.session_id, db)

    # 1. Persist user message
    db.add(models.ChatMessage(
        ticket_id=ticket.id,
        role="user",
        content=payload.user_message.strip(),
    ))
    db.flush()

    required_qs = _required_questions(ticket)
    answered_so_far: dict = json.loads(ticket.answers_json or "{}")
    curr_index = ticket.current_question_index
    
    # Defensive check: if index is already out of bounds, finalize it
    if curr_index >= len(required_qs):
        logger.warning(f"Ticket {ticket.id} received message but index is already at max. Auto-closing.")
        ticket.status = "open"
        db.commit()
        return schemas.ChatMessageResponse(
            assistant_message="Talebiniz zaten alınmıştı. Teşekkürler!",
            completed=True,
            ticket_id=ticket.id
        )

    current_question = required_qs[curr_index]

    # 2. LLM as a Judge: does the message answer the current question?
    try:
        eval_result = llm_service.evaluate_answer(
            current_question=current_question,
            user_latest_message=payload.user_message.strip()
        )
    except Exception as exc:
        logger.error("LLM inference error: %s", exc, exc_info=True)
        # Safe fallback: don't advance the state, ask for clarification
        eval_result = {
            "is_valid": False,
            "extracted_answer": "",
            "reason_if_invalid": "Üzgünüm, yanıtınızı işlerken bir sorun oluştu. Lütfen tekrar ifade edebilir misiniz?"
        }

    is_valid = eval_result.get("is_valid", False)
    extracted = eval_result.get("extracted_answer", "")
    reason = eval_result.get("reason_if_invalid", "Lütfen soruyu tekrar cevaplayın.")

    assistant_reply = ""
    completed = False
    
    if is_valid:
        # Save answer
        answered_so_far[current_question] = extracted
        ticket.answers_json = json.dumps(answered_so_far, ensure_ascii=False)
        ticket.current_question_index += 1
        
        # Check if done
        if ticket.current_question_index >= len(required_qs):
            completed = True
            assistant_reply = "Teşekkürler! Gerekli tüm bilgileri aldım. Destek talebiniz oluşturuluyor."
            ticket.status = "open"
            
            # Generate natural language summary
            try:
                summary_text = llm_service.generate_ticket_summary(ticket.category.name, answered_so_far)
                ticket.summary = summary_text
            except Exception as exc:
                logger.error("Failed to generate ticket summary: %s", exc, exc_info=True)
                ticket.summary = "Özet oluşturulamadı."

            logger.info(f"Ticket #{ticket.id} finalized. Answers: {list(answered_so_far.keys())}")
        else:
            # Ask next question
            next_q = required_qs[ticket.current_question_index]
            assistant_reply = f"Harika, bunu not aldım. Sıradaki sorumuz: {next_q}"
    else:
        # Invalid / Off-topic: do NOT advance index, ask for clarification AND repeat the question
        assistant_reply = f"{reason}\n\n**Soru:** {current_question}"

    # 3. Persist assistant reply
    db.add(models.ChatMessage(
        ticket_id=ticket.id, 
        role="assistant", 
        content=assistant_reply
    ))
    db.commit()

    return schemas.ChatMessageResponse(
        assistant_message=assistant_reply,
        completed=completed,
        ticket_id=ticket.id if completed else None,
    )


@router.get(
    "/session/{session_id}",
    response_model=schemas.ChatSessionStatus,
    summary="Get the current status of a chat session",
)
def get_session_status(session_id: int, db: Session = Depends(get_db)):
    """
    Returns the current answered state and remaining questions for a session.
    Useful for debugging and progress indicators in the frontend.
    """
    ticket = db.get(models.Ticket, session_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Session not found.")

    required = _required_questions(ticket)
    answered = json.loads(ticket.answers_json or "{}")
    unanswered = [q for q in required if q not in answered]

    return schemas.ChatSessionStatus(
        session_id=session_id,
        status=ticket.status,
        total_questions=len(required),
        answered_count=len(answered),
        unanswered_questions=unanswered,
        answers=answered,
    )
