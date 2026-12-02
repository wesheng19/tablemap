"""Auth and household endpoints (DESIGN.md section 4 C).

Identity comes only from the signed, HttpOnly session cookie (Starlette SessionMiddleware), never
from a request body. `current_user` guards every other /api endpoint.
"""

import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .service import AuthError, AuthService, User

router = APIRouter(prefix="/api")


class SignupBody(BaseModel):
    username: str
    password: str
    display_name: str
    invite_code: str | None = None


class LoginBody(BaseModel):
    username: str
    password: str


class JoinBody(BaseModel):
    code: str


class InviteBody(BaseModel):
    relation: str | None = None   # what I call the person I'm inviting, e.g. "wife"


class MemberBody(BaseModel):
    name: str
    relation: str | None = None


class RelationBody(BaseModel):
    member_id: str
    relation: str


def auth_service(request: Request) -> AuthService:
    return request.app.state.auth


def current_user(request: Request, auth: AuthService = Depends(auth_service)) -> User:
    uid = request.session.get("uid")
    user = auth.user(uid) if uid else None
    if user is None:
        request.session.clear()
        raise HTTPException(401, "Sign in first.")
    return user


def _start_session(request: Request, user: User) -> None:
    request.session.clear()
    request.session.update({"uid": user.id, "iat": int(time.time())})


def _guard(fn, *args):
    try:
        return fn(*args)
    except AuthError as e:
        raise HTTPException(e.status, e.message) from None


@router.post("/auth/signup")
def signup(body: SignupBody, request: Request, auth: AuthService = Depends(auth_service)) -> dict:
    user = _guard(auth.signup, body.username, body.password, body.display_name, body.invite_code)
    _start_session(request, user)
    return me_payload(user, auth)


@router.post("/auth/login")
def login(body: LoginBody, request: Request, auth: AuthService = Depends(auth_service)) -> dict:
    client = request.client.host if request.client else ""
    user = _guard(auth.login, body.username, body.password, client)
    _start_session(request, user)
    return me_payload(user, auth)


@router.post("/auth/logout")
def logout(request: Request) -> dict:
    request.session.clear()
    return {"ok": True}


@router.get("/auth/me")
def me(user: User = Depends(current_user), auth: AuthService = Depends(auth_service)) -> dict:
    return me_payload(user, auth)


@router.post("/household/invites")
def create_invite(body: InviteBody | None = None, user: User = Depends(current_user),
                  auth: AuthService = Depends(auth_service)) -> dict:
    return _guard(auth.create_invite, user, body.relation if body else None)


@router.post("/household/join")
def join(body: JoinBody, user: User = Depends(current_user), auth: AuthService = Depends(auth_service)) -> dict:
    return me_payload(_guard(auth.join, user, body.code), auth)


@router.post("/household/members")
def add_member(body: MemberBody, user: User = Depends(current_user), auth: AuthService = Depends(auth_service)) -> dict:
    _guard(auth.add_member, user, body.name, body.relation)
    return me_payload(user, auth)


@router.put("/household/relations")
def set_relation(body: RelationBody, user: User = Depends(current_user), auth: AuthService = Depends(auth_service)) -> dict:
    _guard(auth.set_relation, user, body.member_id, body.relation)
    return me_payload(user, auth)


def me_payload(user: User, auth: AuthService) -> dict:
    hh = auth.household_for(user.id)
    return {
        "user": {"id": user.id, "username": user.username, "display_name": user.display_name},
        "household": {"id": hh.id, "name": hh.name, "members": [
            {"id": m.id, "name": m.name, "has_account": m.is_user, "is_me": m.id == user.id,
             "relation": m.relations.get(user.id)} for m in hh.members]},
    }
