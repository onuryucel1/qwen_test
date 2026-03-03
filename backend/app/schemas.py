from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict


# ── Required Questions ────────────────────────────────────────────────────────

class RequiredQuestionCreate(BaseModel):
    question_text: str
    sort_order: int = 0


class RequiredQuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    question_text: str
    sort_order: int


# ── Categories ────────────────────────────────────────────────────────────────

class CategoryCreate(BaseModel):
    name: str
    description: Optional[str] = None
    parent_id: Optional[int] = None
    questions: list[RequiredQuestionCreate] = []


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: Optional[str]
    parent_id: Optional[int]
    created_at: datetime
    questions: list[RequiredQuestionOut] = []
    subcategories: list["CategoryOut"] = []


class CategorySummary(BaseModel):
    """Lightweight version for list endpoints — no questions/subcategories."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: Optional[str]
    parent_id: Optional[int]
    created_at: datetime


# ── Chat ─────────────────────────────────────────────────────────────────────

class ChatStartRequest(BaseModel):
    category_id: int


class ChatStartResponse(BaseModel):
    session_id: int          # ticket ID used as session key
    message: str             # LLM's opening message


class ChatMessageRequest(BaseModel):
    session_id: int
    user_message: str


class ChatMessageResponse(BaseModel):
    assistant_message: str
    completed: bool
    ticket_id: Optional[int] = None


class ChatSessionStatus(BaseModel):
    """Returned by GET /api/chat/session/{id} for frontend progress indicators."""
    session_id: int
    status: str
    total_questions: int
    answered_count: int
    unanswered_questions: list[str]
    answers: dict[str, str]


# ── Tickets ───────────────────────────────────────────────────────────────────

class TicketCreate(BaseModel):
    """Used by POST /api/tickets to directly save a finalized ticket."""
    category_id: int
    answers: dict[str, str]   # {question_text: answer}


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    created_at: datetime


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_id: int
    status: str
    current_question_index: int
    answers: dict[str, str]
    summary: Optional[str] = None
    created_at: datetime
    messages: list[ChatMessageOut] = []


class TicketSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_id: int
    status: str
    created_at: datetime
