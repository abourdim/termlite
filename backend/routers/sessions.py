"""
TermLite — Sessions v2
CRUD for saved connection profiles.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from backend.store import JsonStore

router = APIRouter(prefix="/api/sessions", tags=["sessions"])
store = JsonStore("sessions")


class SessionIn(BaseModel):
    name: str = ""
    host: str
    port: int = 22
    username: str = ""
    password: str = ""
    keydata: str = ""
    protocol: str = "ssh"
    group: str = ""
    use_key: bool = False


@router.get("/")
async def list_sessions():
    return store.all()


@router.post("/", status_code=201)
@router.post("", status_code=201, include_in_schema=False)
async def create_session(s: SessionIn):
    return store.add(s.model_dump())


@router.get("/{sid}")
async def get_session(sid: int):
    item = store.get(sid)
    if not item:
        raise HTTPException(404)
    return item


@router.put("/{sid}")
async def update_session(sid: int, s: SessionIn):
    item = store.update(sid, s.model_dump())
    if not item:
        raise HTTPException(404)
    return item


@router.delete("/{sid}", status_code=204)
async def delete_session(sid: int):
    if not store.delete(sid):
        raise HTTPException(404)
