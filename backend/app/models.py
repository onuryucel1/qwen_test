import json
from datetime import datetime

from sqlalchemy import (
    Column, Integer, String, Text, DateTime, ForeignKey, func
)
from sqlalchemy.orm import relationship

from app.database import Base


class Category(Base):
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), unique=True, nullable=False)
    description = Column(Text, nullable=True)
    parent_id = Column(Integer, ForeignKey("categories.id"), nullable=True)
    created_at = Column(DateTime, default=func.now(), nullable=False)

    # Hierarchical relationships
    parent = relationship("Category", remote_side=[id], back_populates="subcategories")
    subcategories = relationship(
        "Category", 
        back_populates="parent", 
        cascade="all, delete-orphan",
        order_by="Category.name"
    )

    questions = relationship(
        "RequiredQuestion",
        back_populates="category",
        cascade="all, delete-orphan",
        order_by="RequiredQuestion.sort_order",
    )
    tickets = relationship("Ticket", back_populates="category")


class RequiredQuestion(Base):
    __tablename__ = "required_questions"

    id = Column(Integer, primary_key=True, index=True)
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=False)
    question_text = Column(Text, nullable=False)
    sort_order = Column(Integer, default=0, nullable=False)

    category = relationship("Category", back_populates="questions")


class Ticket(Base):
    __tablename__ = "tickets"

    id = Column(Integer, primary_key=True, index=True)
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=False)
    status = Column(String(30), default="open", nullable=False)
    current_question_index = Column(Integer, default=0, nullable=False)
    answers_json = Column(Text, nullable=False, default="{}")
    summary = Column(Text, nullable=True)
    created_at = Column(DateTime, default=func.now(), nullable=False)

    category = relationship("Category", back_populates="tickets")
    messages = relationship(
        "ChatMessage",
        back_populates="ticket",
        cascade="all, delete-orphan",
        order_by="ChatMessage.created_at",
    )

    @property
    def answers(self) -> dict:
        return json.loads(self.answers_json or "{}")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(Integer, ForeignKey("tickets.id"), nullable=False)
    role = Column(String(20), nullable=False)   # "user" | "assistant"
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=func.now(), nullable=False)

    ticket = relationship("Ticket", back_populates="messages")
