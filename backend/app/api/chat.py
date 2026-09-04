import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import client as agent_client
from app.database import async_session_factory, get_db
from app.logging_config import get_logger
from app.models import ChatMessage, Project
from app.schemas import ChatMessageOut, ChatRequest

router = APIRouter(prefix="/api/projects/{project_id}/chat", tags=["chat"])
logger = get_logger(__name__)


@router.get("", response_model=list[ChatMessageOut])
async def get_chat_history(project_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[ChatMessage]:
    result = await db.execute(
        select(ChatMessage).where(ChatMessage.project_id == project_id).order_by(ChatMessage.created_at)
    )
    return list(result.scalars().all())


@router.post("")
async def send_chat_message(
    project_id: uuid.UUID, payload: ChatRequest, db: AsyncSession = Depends(get_db)
) -> StreamingResponse:
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    user_message = ChatMessage(project_id=project_id, role="user", content=payload.message)
    db.add(user_message)
    await db.commit()

    async def event_stream():
        full_text = ""
        try:
            async for event in agent_client.stream_chat(project_id, payload.message):
                if event["type"] == "done":
                    full_text = event.get("full_text", full_text)
                yield f"data: {json.dumps(event)}\n\n"
        finally:
            if full_text:
                async with async_session_factory() as session:
                    session.add(ChatMessage(project_id=project_id, role="assistant", content=full_text))
                    await session.commit()
            else:
                logger.warning("Chat stream for project %s produced no assistant text", project_id)

    return StreamingResponse(event_stream(), media_type="text/event-stream")
