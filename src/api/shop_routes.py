"""``/api/v1/shop``: a shop owner drops two files and gets the page of ads that lose money. Off unless flag ``shop_page``."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from src.api.routes import Service, get_shop_store, require_manager
from src.config import Settings, get_settings
from src.flags import flag
from src.services.auth import AuthUser
from src.shop.store import Kind, ShopError, ShopStore


def _switched_on() -> None:
    if not flag("shop_page"):
        raise HTTPException(status_code=404)


def _owner(user: Annotated[AuthUser, Depends(require_manager)]) -> AuthUser:
    """Let in only who brings their own data: files of a company Manager would never be read by their questions."""
    if not user.own_data:
        raise ShopError("company_data", "Tài khoản này dùng dữ liệu có sẵn của công ty, không cần thả file.", 403)
    return user


class Answer(BaseModel):
    key: str = Field(max_length=200)
    value: str = Field(max_length=500)


class ReadRequest(BaseModel):
    answer: Answer | None = None


router = APIRouter(prefix="/shop", dependencies=[Depends(_switched_on)])
Owner = Annotated[AuthUser, Depends(_owner)]
Store = Annotated[ShopStore, Depends(get_shop_store)]


async def shop_error_handler(_request: Request, exc: ShopError) -> JSONResponse:
    """Same ``{code, message}`` body as the other errors. Registered in ``src/main.py``."""
    return JSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})


@router.post("/files")
async def add_file(request: Request, owner: Owner, store: Store, settings: Annotated[Settings, Depends(get_settings)], kind: Kind, name: Annotated[str, Query(max_length=200)] = "file.csv") -> dict:
    """Take one file as the raw request body. It stays in memory until ``/shop/read`` is done with it."""
    limit, parts, size = settings.shop_file_max_mb * 1_000_000, [], 0
    async for part in request.stream():
        size += len(part)
        if size > limit:  # counted while it arrives: the length the client announces may be wrong
            raise ShopError("file_too_large", f"File quá lớn, tối đa {settings.shop_file_max_mb} MB.", 413)
        parts.append(part)
    if not size:
        raise ShopError("empty_file", "File trống.", 422)
    return await run_in_threadpool(store.add_file, owner.user_id, kind, name, b"".join(parts))


@router.post("/read")
def read(body: ReadRequest, owner: Owner, store: Store) -> dict:
    """Read the files, or go on after one answer. Returns ``{question}`` or ``{shop}``."""
    return store.read(owner.user_id, (body.answer.key, body.answer.value) if body.answer else None)


@router.delete("/files", status_code=204, response_model=None)
def forget_files(owner: Owner, store: Store) -> Response:
    """Drop the files that were being read, e.g. to choose others."""
    store.drop_draft(owner.user_id)
    return Response(status_code=204)


@router.get("")
def get_shop(user: Annotated[AuthUser, Depends(require_manager)], store: Store) -> dict:
    """Return ``{own, shop}``: ``own`` = this Manager asks about their own files; ``shop`` is null until there are any."""
    return {"own": user.own_data, "shop": store.shop(user.user_id) if user.own_data else None}


@router.delete("", status_code=204, response_model=None)
async def delete_shop(owner: Owner, store: Store, service: Service) -> Response:
    """Delete the shop's database and pages, and its questions: their reports hold the shop's numbers too."""
    await run_in_threadpool(store.delete, owner.user_id)
    for record in service.store.list_newest_first():
        if record.ticket.created_by == owner.user_id:
            await service.delete(record.ticket.ticket_id, owner)
    return Response(status_code=204)
