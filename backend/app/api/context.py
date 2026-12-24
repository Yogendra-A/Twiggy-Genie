from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.services.context_service import get_contextual_recommendations

router = APIRouter(prefix="/context", tags=["context"])


@router.get("/recommendations")
async def read_contextual_recommendations(
    limit: int = Query(default=4, ge=1, le=8),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await get_contextual_recommendations(db, current_user, limit=limit)
