"""
TermLite — Auth Router v2
Vault management, credential store, audit log.
"""
from fastapi import APIRouter, HTTPException, Request, Response, Depends
from pydantic import BaseModel
from backend.vault import vault
from backend.auth import (create_token, validate_token, revoke_token,
                           require_auth, auth_rate_limiter, get_client_ip)
from backend.audit import log_event, recent as audit_recent

router = APIRouter(prefix="/api/auth", tags=["auth"])


class PasswordIn(BaseModel):
    password: str

class CredentialIn(BaseModel):
    key: str
    secret: str

class ChangePasswordIn(BaseModel):
    old_password: str
    new_password: str


@router.get("/status")
async def vault_status():
    return {
        "initialized": vault.is_initialized,
        "unlocked": vault.is_unlocked,
        "stored_count": len(vault.list_keys()) if vault.is_unlocked else 0,
    }


@router.post("/init")
async def vault_init(body: PasswordIn, request: Request, response: Response):
    if vault.is_initialized:
        raise HTTPException(400, "Already initialized")
    vault.initialize(body.password)
    token = create_token()
    response.set_cookie("termlite_token", token, httponly=True, samesite="strict", max_age=3600)
    log_event("vault.init", ip=get_client_ip(request))
    return {"token": token}


@router.post("/unlock")
async def vault_unlock(body: PasswordIn, request: Request, response: Response):
    ip = get_client_ip(request)
    if not auth_rate_limiter.check(ip):
        log_event("vault.rate_limited", ip=ip)
        raise HTTPException(429, "Too many attempts")
    if not vault.is_initialized:
        raise HTTPException(400, "Not initialized")
    if vault.unlock(body.password):
        token = create_token()
        response.set_cookie("termlite_token", token, httponly=True, samesite="strict", max_age=3600)
        log_event("vault.unlock", ip=ip)
        return {"token": token}
    log_event("vault.unlock_fail", ip=ip)
    raise HTTPException(403, "Wrong password")


@router.post("/login")
async def login(body: PasswordIn, request: Request, response: Response):
    """Unified login: auto-init vault on first use, unlock on subsequent."""
    ip = get_client_ip(request)
    if not auth_rate_limiter.check(ip):
        log_event("auth.rate_limited", ip=ip)
        raise HTTPException(429, "Too many attempts")
    if not vault.is_initialized:
        vault.initialize(body.password)
        token = create_token()
        response.set_cookie("termlite_token", token, httponly=True, samesite="strict", max_age=3600)
        log_event("vault.init", ip=ip)
        return {"token": token}
    if vault.unlock(body.password):
        token = create_token()
        response.set_cookie("termlite_token", token, httponly=True, samesite="strict", max_age=3600)
        log_event("auth.login", ip=ip)
        return {"token": token}
    log_event("auth.login_fail", ip=ip)
    raise HTTPException(403, "Wrong password")


@router.post("/lock")
async def vault_lock(request: Request):
    token = request.headers.get("X-Auth-Token", request.cookies.get("termlite_token", ""))
    vault.lock()
    revoke_token(token)
    log_event("vault.lock", ip=get_client_ip(request))
    return {"msg": "Locked"}


@router.post("/credentials")
async def store_credential(body: CredentialIn, token: str = Depends(require_auth)):
    vault.store(body.key, body.secret)
    log_event("credential.store", body.key)
    return {"stored": body.key}


@router.get("/credentials")
async def list_credentials(token: str = Depends(require_auth)):
    return {"keys": vault.list_keys()}


@router.get("/credentials/{key}")
async def get_credential(key: str, token: str = Depends(require_auth)):
    secret = vault.retrieve(key)
    if secret is None:
        raise HTTPException(404)
    return {"key": key, "secret": secret}


@router.delete("/credentials/{key}")
async def delete_credential(key: str, token: str = Depends(require_auth)):
    if not vault.remove(key):
        raise HTTPException(404)
    log_event("credential.delete", key)
    return {"deleted": key}


@router.post("/change-password")
async def change_password(body: ChangePasswordIn, token: str = Depends(require_auth)):
    if vault.change_password(body.old_password, body.new_password):
        log_event("vault.password_changed")
        return {"msg": "Changed"}
    raise HTTPException(403, "Wrong old password")


@router.get("/audit")
async def get_audit(n: int = 50, token: str = Depends(require_auth)):
    return {"entries": audit_recent(n)}
