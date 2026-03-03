from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app import models, schemas

router = APIRouter(prefix="/api/categories", tags=["Admin – Categories"])


# ── Helper ────────────────────────────────────────────────────────────────────

def _get_category_or_404(category_id: int, db: Session) -> models.Category:
    cat = db.get(models.Category, category_id)
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found.")
    return cat


@router.post("", response_model=schemas.CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(payload: schemas.CategoryCreate, db: Session = Depends(get_db)):
    # Check uniqueness (name must be unique globally or within parent? User didn't specify, I'll keep it globally unique for now)
    existing = db.query(models.Category).filter(models.Category.name == payload.name).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Category '{payload.name}' already exists.")

    category = models.Category(
        name=payload.name, 
        description=payload.description,
        parent_id=payload.parent_id
    )
    db.add(category)
    db.flush()  # get category.id before adding questions

    for i, q in enumerate(payload.questions):
        question = models.RequiredQuestion(
            category_id=category.id,
            question_text=q.question_text,
            sort_order=q.sort_order if q.sort_order else i,
        )
        db.add(question)

    db.commit()
    db.refresh(category)
    return category


@router.get("", response_model=list[schemas.CategoryOut])
def list_categories(parent_id: Optional[int] = None, db: Session = Depends(get_db)):
    """
    List categories. If parent_id is provided, filters by parent.
    If parent_id is not provided, returns ALL categories (useful for some admin views).
    """
    query = db.query(models.Category)
    if parent_id is not None:
        query = query.filter(models.Category.parent_id == parent_id)
    return query.order_by(models.Category.created_at.desc()).all()


@router.get("/{category_id}", response_model=schemas.CategoryOut)
def get_category(category_id: int, db: Session = Depends(get_db)):
    return _get_category_or_404(category_id, db)


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: int, db: Session = Depends(get_db)):
    category = _get_category_or_404(category_id, db)
    db.delete(category)
    db.commit()


@router.post(
    "/{category_id}/questions",
    response_model=schemas.CategoryOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add required questions to an existing category",
)
def add_questions_to_category(
    category_id: int,
    payload: list[schemas.RequiredQuestionCreate],
    db: Session = Depends(get_db),
):
    """
    Append one or more required questions to an existing category.
    Existing questions are preserved; sort_order continues from the current max.
    """
    category = _get_category_or_404(category_id, db)

    if not payload:
        raise HTTPException(status_code=422, detail="Please provide at least one question.")

    # Determine the starting sort_order
    current_max = max((q.sort_order for q in category.questions), default=-1)

    for i, q in enumerate(payload, start=1):
        db.add(models.RequiredQuestion(
            category_id=category.id,
            question_text=q.question_text,
            sort_order=q.sort_order if q.sort_order != 0 else current_max + i,
        ))

    db.commit()
    db.refresh(category)
    return category

