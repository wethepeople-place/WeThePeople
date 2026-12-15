"""Authenticated one-to-one messaging using the canonical WTP identity.

The REST API is authoritative and the WebSocket is only a delivery hint.  A
client that reconnects can always recover by listing messages after its last
known id.  This keeps messaging reliable without introducing a second auth
provider or making correctness depend on an in-memory socket.
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from models.auth_models import User
from models.database import SessionLocal, get_db
from models.messaging_models import (
    DirectConversation,
    DirectMessage,
    DirectMessagePreference,
    DirectMessageReadState,
    DirectMessageReport,
)
from models.social_models import DiscussionBlock, DiscussionFollow
from services.jwt_auth import (
    create_access_token,
    get_current_user,
    token_matches_session,
    verify_token,
)
from services.rate_limit_store import check_rate_limit

router = APIRouter(prefix="/messages", tags=["messages"])

MESSAGE_LIMIT = 30
CONVERSATION_LIMIT = 8
REPORT_LIMIT = 5
SEARCH_LIMIT = 30


class StartConversationRequest(BaseModel):
    recipient_id: int
    body: Optional[str] = Field(default=None, max_length=4000)
    client_message_id: Optional[str] = Field(default=None, min_length=8, max_length=64)

    @field_validator("body")
    @classmethod
    def clean_optional_body(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        return value or None


class SendMessageRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    client_message_id: str = Field(min_length=8, max_length=64)

    @field_validator("body")
    @classmethod
    def body_must_have_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message must contain text")
        return value


class ReadRequest(BaseModel):
    last_read_message_id: Optional[int] = None


class PreferenceRequest(BaseModel):
    policy: Literal["everyone", "requests", "following", "nobody"]


class ReportRequest(BaseModel):
    message_id: int
    reason: str = Field(min_length=1, max_length=100)
    details: Optional[str] = Field(default=None, max_length=2000)


class SocketHub:
    """Best-effort single-process fan-out; REST remains the source of truth."""

    def __init__(self) -> None:
        self._connections: dict[int, set[WebSocket]] = defaultdict(set)

    async def connect(self, user_id: int, socket: WebSocket) -> None:
        await socket.accept()
        self._connections[user_id].add(socket)

    def disconnect(self, user_id: int, socket: WebSocket) -> None:
        self._connections[user_id].discard(socket)
        if not self._connections[user_id]:
            self._connections.pop(user_id, None)

    async def send(self, user_id: int, payload: dict) -> None:
        dead: list[WebSocket] = []
        for socket in tuple(self._connections.get(user_id, ())):
            try:
                await socket.send_json(payload)
            except Exception:
                dead.append(socket)
        for socket in dead:
            self.disconnect(user_id, socket)


hub = SocketHub()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _rate_limit(request: Request, user: User, endpoint: str, maximum: int, db: Session) -> None:
    host = request.client.host if request.client else "unknown"
    allowed, _, reset_at = check_rate_limit(
        ip=f"user:{user.id}:ip:{host}",
        endpoint=endpoint,
        max_requests=maximum,
        window_seconds=60,
        db=db,
    )
    if not allowed:
        retry_after = max(1, int(reset_at - _now().timestamp()))
        raise HTTPException(status_code=429, detail="Rate limit exceeded", headers={"Retry-After": str(retry_after)})


def _pair(left: int, right: int) -> tuple[int, int]:
    return (left, right) if left < right else (right, left)


def _other_id(conversation: DirectConversation, user_id: int) -> int:
    return conversation.user_high_id if conversation.user_low_id == user_id else conversation.user_low_id


def _participant(conversation: DirectConversation, user_id: int) -> bool:
    return user_id in (conversation.user_low_id, conversation.user_high_id)


def _conversation_or_404(conversation_id: int, user: User, db: Session) -> DirectConversation:
    row = (
        db.query(DirectConversation)
        .options(joinedload(DirectConversation.low_user), joinedload(DirectConversation.high_user))
        .filter(DirectConversation.id == conversation_id)
        .first()
    )
    if row is None or not _participant(row, user.id):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return row


def _blocked(left_id: int, right_id: int, db: Session) -> bool:
    return db.query(DiscussionBlock.id).filter(or_(
        and_(DiscussionBlock.blocker_id == left_id, DiscussionBlock.blocked_id == right_id),
        and_(DiscussionBlock.blocker_id == right_id, DiscussionBlock.blocked_id == left_id),
    )).first() is not None


def _follows(follower_id: int, followed_id: int, db: Session) -> bool:
    return db.query(DiscussionFollow.id).filter_by(
        follower_id=follower_id,
        followed_id=followed_id,
    ).first() is not None


def _preference(user_id: int, db: Session) -> str:
    row = db.get(DirectMessagePreference, user_id)
    return row.policy if row else "requests"


def _new_conversation_delivery(sender_id: int, recipient_id: int, db: Session) -> Literal["direct", "request", "unavailable"]:
    """Resolve how a new message should reach the recipient."""
    policy = _preference(recipient_id, db)
    recipient_follows_sender = _follows(recipient_id, sender_id, db)
    if policy == "nobody" or (policy == "following" and not recipient_follows_sender):
        return "unavailable"
    if policy == "everyone" or recipient_follows_sender:
        return "direct"
    return "request"


def _messageable_user_payload(member: User, viewer: User, db: Session) -> dict:
    low_id, high_id = _pair(viewer.id, member.id)
    conversation = db.query(DirectConversation).filter_by(
        user_low_id=low_id,
        user_high_id=high_id,
    ).first()
    if conversation is not None:
        delivery = "unavailable" if conversation.status == "declined" else (
            "request" if conversation.status == "pending" else "direct"
        )
    else:
        delivery = _new_conversation_delivery(viewer.id, member.id, db)
    return {
        "id": member.id,
        "username": member.username or f"member{member.id}",
        "display_name": member.display_name or "WeThePeople member",
        "can_message": delivery != "unavailable",
        "message_delivery": delivery,
        "conversation_id": conversation.id if conversation and conversation.status != "declined" else None,
    }


def _message_payload(row: DirectMessage) -> dict:
    return {
        "id": row.id,
        "conversation_id": row.conversation_id,
        "sender_id": row.sender_id,
        "client_message_id": row.client_message_id,
        "body": row.body,
        "created_at": _iso(row.created_at),
    }


def _conversation_payload(row: DirectConversation, user: User, db: Session) -> dict:
    other_id = _other_id(row, user.id)
    other = row.high_user if row.user_low_id == user.id else row.low_user
    last = (
        db.query(DirectMessage)
        .filter(DirectMessage.conversation_id == row.id)
        .order_by(DirectMessage.id.desc())
        .first()
    )
    read = db.query(DirectMessageReadState).filter_by(conversation_id=row.id, user_id=user.id).first()
    last_read_id = read.last_read_message_id if read and read.last_read_message_id else 0
    unread = db.query(func.count(DirectMessage.id)).filter(
        DirectMessage.conversation_id == row.id,
        DirectMessage.sender_id != user.id,
        DirectMessage.id > last_read_id,
    ).scalar() or 0
    pending_outgoing = row.status == "pending" and row.requester_id == user.id
    pending_incoming = row.status == "pending" and row.requester_id != user.id
    sent_in_pending = 0
    if pending_outgoing:
        sent_in_pending = db.query(func.count(DirectMessage.id)).filter_by(
            conversation_id=row.id,
            sender_id=user.id,
        ).scalar() or 0
    return {
        "id": row.id,
        "status": row.status,
        "request_direction": "outgoing" if pending_outgoing else "incoming" if pending_incoming else None,
        "other_user": {
            "id": other_id,
            "username": (other.username or f"member{other_id}") if other else f"member{other_id}",
            "display_name": (other.display_name or "WeThePeople member") if other else "WeThePeople member",
        },
        "last_message": _message_payload(last) if last else None,
        "unread_count": int(unread),
        "blocked": _blocked(user.id, other_id, db),
        "can_send": (
            row.status == "accepted"
            or (pending_outgoing and sent_in_pending == 0)
        ) and not _blocked(user.id, other_id, db),
        "created_at": _iso(row.created_at),
        "last_message_at": _iso(row.last_message_at),
    }


@router.get("/users")
def search_users(
    request: Request,
    q: str = Query(min_length=2, max_length=80),
    limit: int = Query(default=20, ge=1, le=20),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "messages:user-search", SEARCH_LIMIT, db)
    search_query = q.strip().lower().lstrip("@")
    blocked_subquery = db.query(DiscussionBlock.blocked_id).filter(DiscussionBlock.blocker_id == user.id)
    blocked_by_subquery = db.query(DiscussionBlock.blocker_id).filter(DiscussionBlock.blocked_id == user.id)
    rows = db.query(User).filter(
        User.id != user.id,
        User.is_active == 1,
        User.suspended_at.is_(None),
        or_(
            User.username.ilike(f"%{search_query}%"),
            User.display_name.ilike(f"%{search_query}%"),
        ),
        ~User.id.in_(blocked_subquery),
        ~User.id.in_(blocked_by_subquery),
    ).order_by(
        func.lower(func.coalesce(User.display_name, User.username, "")),
        User.id.asc(),
    ).limit(limit).all()
    return {
        "items": [
            _messageable_user_payload(row, user, db)
            for row in rows
        ]
    }


@router.get("/users/{member_id}")
def get_messageable_user(
    member_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if member_id == user.id:
        raise HTTPException(status_code=400, detail="You cannot message yourself")
    member = db.get(User, member_id)
    if member is None or not member.is_active or member.suspended_at is not None:
        raise HTTPException(status_code=404, detail="Member not found")
    if _blocked(user.id, member.id, db):
        raise HTTPException(status_code=404, detail="Member not found")
    return _messageable_user_payload(member, user, db)


@router.get("/preferences")
def get_preferences(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"policy": _preference(user.id, db)}


@router.put("/preferences")
def update_preferences(
    body: PreferenceRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.get(DirectMessagePreference, user.id)
    if row is None:
        row = DirectMessagePreference(user_id=user.id, policy=body.policy)
        db.add(row)
    else:
        row.policy = body.policy
        row.updated_at = _now()
    db.commit()
    return {"policy": row.policy}


@router.get("")
def list_conversations(
    view: Literal["inbox", "requests"] = "inbox",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(DirectConversation).options(
        joinedload(DirectConversation.low_user),
        joinedload(DirectConversation.high_user),
    ).filter(or_(
        DirectConversation.user_low_id == user.id,
        DirectConversation.user_high_id == user.id,
    ))
    if view == "requests":
        query = query.filter(
            DirectConversation.status == "pending",
            DirectConversation.requester_id != user.id,
        )
    else:
        query = query.filter(or_(
            DirectConversation.status == "accepted",
            and_(DirectConversation.status == "pending", DirectConversation.requester_id == user.id),
        ))
    rows = query.order_by(DirectConversation.last_message_at.desc(), DirectConversation.id.desc()).all()
    items = [_conversation_payload(row, user, db) for row in rows]
    return {"items": items, "unread_count": sum(item["unread_count"] for item in items)}


@router.get("/summary")
def message_summary(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Cheap badge counts for navigation surfaces.

    This avoids repeatedly hydrating every conversation merely to render the
    global Messages badge.
    """
    participant = or_(
        DirectConversation.user_low_id == user.id,
        DirectConversation.user_high_id == user.id,
    )
    request_count = db.query(func.count(DirectConversation.id)).filter(
        participant,
        DirectConversation.status == "pending",
        DirectConversation.requester_id != user.id,
    ).scalar() or 0
    unread_count = (
        db.query(func.count(DirectMessage.id))
        .join(DirectConversation, DirectConversation.id == DirectMessage.conversation_id)
        .outerjoin(
            DirectMessageReadState,
            and_(
                DirectMessageReadState.conversation_id == DirectConversation.id,
                DirectMessageReadState.user_id == user.id,
            ),
        )
        .filter(
            participant,
            DirectConversation.status == "accepted",
            DirectMessage.sender_id != user.id,
            DirectMessage.id > func.coalesce(DirectMessageReadState.last_read_message_id, 0),
        )
        .scalar()
        or 0
    )
    return {
        "unread_count": int(unread_count),
        "request_count": int(request_count),
        "total_count": int(unread_count + request_count),
    }


@router.post("", status_code=status.HTTP_201_CREATED)
async def start_conversation(
    body: StartConversationRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "messages:start", CONVERSATION_LIMIT, db)
    if body.recipient_id == user.id:
        raise HTTPException(status_code=400, detail="You cannot message yourself")
    recipient = db.get(User, body.recipient_id)
    if recipient is None or not recipient.is_active or recipient.suspended_at is not None:
        raise HTTPException(status_code=404, detail="Member not found")
    if _blocked(user.id, recipient.id, db):
        raise HTTPException(status_code=403, detail="Messaging is unavailable for this member")

    low_id, high_id = _pair(user.id, recipient.id)
    existing = db.query(DirectConversation).options(
        joinedload(DirectConversation.low_user), joinedload(DirectConversation.high_user)
    ).filter_by(user_low_id=low_id, user_high_id=high_id).first()
    if existing:
        if existing.status == "declined":
            raise HTTPException(status_code=403, detail="This message request was declined")
        if body.body:
            if existing.status == "pending":
                if existing.requester_id != user.id:
                    raise HTTPException(status_code=409, detail="Accept this request before replying")
                already_sent = db.query(DirectMessage.id).filter_by(
                    conversation_id=existing.id,
                    sender_id=user.id,
                ).first()
                if already_sent:
                    raise HTTPException(status_code=409, detail="Wait for this member to accept your message request")
            duplicate = None
            if body.client_message_id:
                duplicate = db.query(DirectMessage).filter_by(
                    sender_id=user.id,
                    client_message_id=body.client_message_id,
                ).first()
                if duplicate is not None and duplicate.conversation_id != existing.id:
                    raise HTTPException(status_code=409, detail="Message identifier already used")
            if duplicate is None:
                now = _now()
                message = DirectMessage(
                    conversation_id=existing.id,
                    sender_id=user.id,
                    client_message_id=body.client_message_id or uuid.uuid4().hex,
                    body=body.body,
                    created_at=now,
                )
                db.add(message)
                existing.last_message_at = now
                db.flush()
                read = db.query(DirectMessageReadState).filter_by(
                    conversation_id=existing.id,
                    user_id=user.id,
                ).first()
                if read is None:
                    db.add(DirectMessageReadState(
                        conversation_id=existing.id,
                        user_id=user.id,
                        last_read_message_id=message.id,
                        read_at=now,
                    ))
                else:
                    read.last_read_message_id = message.id
                    read.read_at = now
                db.commit()
                await hub.send(recipient.id, {"type": "message.created", "message": _message_payload(message)})
        return _conversation_payload(existing, user, db)

    delivery = _new_conversation_delivery(user.id, recipient.id, db)
    if delivery == "unavailable":
        raise HTTPException(status_code=403, detail="This member is not accepting new messages from you")

    accepted = delivery == "direct"
    now = _now()
    conversation = DirectConversation(
        user_low_id=low_id,
        user_high_id=high_id,
        requester_id=user.id,
        status="accepted" if accepted else "pending",
        accepted_at=now if accepted else None,
        last_message_at=now,
    )
    db.add(conversation)
    db.flush()
    message = None
    if body.body:
        message = DirectMessage(
            conversation_id=conversation.id,
            sender_id=user.id,
            client_message_id=body.client_message_id or uuid.uuid4().hex,
            body=body.body,
            created_at=now,
        )
        db.add(message)
        db.flush()
        db.add(DirectMessageReadState(
            conversation_id=conversation.id,
            user_id=user.id,
            last_read_message_id=message.id,
            read_at=now,
        ))
    db.commit()
    db.refresh(conversation)
    payload = _conversation_payload(conversation, user, db)
    await hub.send(recipient.id, {"type": "conversation.created", "conversation_id": conversation.id})
    if message:
        await hub.send(recipient.id, {"type": "message.created", "message": _message_payload(message)})
    return payload


@router.get("/{conversation_id}")
def get_conversation(
    conversation_id: int,
    before_id: Optional[int] = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conversation = _conversation_or_404(conversation_id, user, db)
    query = db.query(DirectMessage).filter(DirectMessage.conversation_id == conversation.id)
    if before_id:
        query = query.filter(DirectMessage.id < before_id)
    rows = query.order_by(DirectMessage.id.desc()).limit(limit + 1).all()
    has_more = len(rows) > limit
    rows = list(reversed(rows[:limit]))
    return {
        "conversation": _conversation_payload(conversation, user, db),
        "messages": [_message_payload(row) for row in rows],
        "has_more": has_more,
    }


@router.post("/{conversation_id}/messages", status_code=status.HTTP_201_CREATED)
async def send_message(
    conversation_id: int,
    body: SendMessageRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "messages:send", MESSAGE_LIMIT, db)
    conversation = _conversation_or_404(conversation_id, user, db)
    other_id = _other_id(conversation, user.id)
    if _blocked(user.id, other_id, db):
        raise HTTPException(status_code=403, detail="Messaging is unavailable for this member")
    if conversation.status == "declined":
        raise HTTPException(status_code=403, detail="This message request was declined")
    if conversation.status == "pending":
        if conversation.requester_id != user.id:
            raise HTTPException(status_code=409, detail="Accept this request before replying")
        already_sent = db.query(DirectMessage.id).filter_by(
            conversation_id=conversation.id,
            sender_id=user.id,
        ).first()
        if already_sent:
            raise HTTPException(status_code=409, detail="Wait for this member to accept your message request")

    duplicate = db.query(DirectMessage).filter_by(
        sender_id=user.id,
        client_message_id=body.client_message_id,
    ).first()
    if duplicate:
        if duplicate.conversation_id != conversation.id:
            raise HTTPException(status_code=409, detail="Message identifier already used")
        return _message_payload(duplicate)

    now = _now()
    message = DirectMessage(
        conversation_id=conversation.id,
        sender_id=user.id,
        client_message_id=body.client_message_id,
        body=body.body,
        created_at=now,
    )
    db.add(message)
    conversation.last_message_at = now
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        duplicate = db.query(DirectMessage).filter_by(
            sender_id=user.id,
            client_message_id=body.client_message_id,
        ).first()
        if duplicate and duplicate.conversation_id == conversation.id:
            return _message_payload(duplicate)
        raise HTTPException(status_code=409, detail="Message could not be saved")

    read = db.query(DirectMessageReadState).filter_by(conversation_id=conversation.id, user_id=user.id).first()
    if read is None:
        read = DirectMessageReadState(conversation_id=conversation.id, user_id=user.id)
        db.add(read)
    read.last_read_message_id = message.id
    read.read_at = now
    db.commit()
    db.refresh(message)
    payload = _message_payload(message)
    await hub.send(other_id, {"type": "message.created", "message": payload})
    await hub.send(user.id, {"type": "message.created", "message": payload})
    return payload


@router.post("/{conversation_id}/accept")
async def accept_request(
    conversation_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conversation = _conversation_or_404(conversation_id, user, db)
    if conversation.status != "pending" or conversation.requester_id == user.id:
        raise HTTPException(status_code=409, detail="No incoming request to accept")
    conversation.status = "accepted"
    conversation.accepted_at = _now()
    db.commit()
    requester_id = conversation.requester_id
    await hub.send(requester_id, {"type": "conversation.accepted", "conversation_id": conversation.id})
    return _conversation_payload(conversation, user, db)


@router.post("/{conversation_id}/decline")
async def decline_request(
    conversation_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conversation = _conversation_or_404(conversation_id, user, db)
    if conversation.status != "pending" or conversation.requester_id == user.id:
        raise HTTPException(status_code=409, detail="No incoming request to decline")
    conversation.status = "declined"
    conversation.declined_at = _now()
    db.commit()
    await hub.send(conversation.requester_id, {"type": "conversation.declined", "conversation_id": conversation.id})
    return {"status": "declined"}


@router.post("/{conversation_id}/read")
async def mark_read(
    conversation_id: int,
    body: ReadRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conversation = _conversation_or_404(conversation_id, user, db)
    message_query = db.query(DirectMessage).filter(DirectMessage.conversation_id == conversation.id)
    if body.last_read_message_id is not None:
        message = message_query.filter(DirectMessage.id == body.last_read_message_id).first()
        if message is None:
            raise HTTPException(status_code=400, detail="Message does not belong to this conversation")
    else:
        message = message_query.order_by(DirectMessage.id.desc()).first()
    read = db.query(DirectMessageReadState).filter_by(conversation_id=conversation.id, user_id=user.id).first()
    if read is None:
        read = DirectMessageReadState(conversation_id=conversation.id, user_id=user.id)
        db.add(read)
    if message and (read.last_read_message_id or 0) < message.id:
        read.last_read_message_id = message.id
    read.read_at = _now()
    db.commit()
    other_id = _other_id(conversation, user.id)
    await hub.send(other_id, {
        "type": "conversation.read",
        "conversation_id": conversation.id,
        "user_id": user.id,
        "last_read_message_id": read.last_read_message_id,
    })
    return {"status": "read", "last_read_message_id": read.last_read_message_id}


@router.post("/{conversation_id}/reports", status_code=status.HTTP_201_CREATED)
def report_message(
    conversation_id: int,
    body: ReportRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "messages:report", REPORT_LIMIT, db)
    conversation = _conversation_or_404(conversation_id, user, db)
    message = db.query(DirectMessage).filter_by(
        id=body.message_id,
        conversation_id=conversation.id,
    ).first()
    if message is None:
        raise HTTPException(status_code=404, detail="Message not found")
    if message.sender_id == user.id:
        raise HTTPException(status_code=400, detail="You cannot report your own message")
    db.add(DirectMessageReport(
        reporter_id=user.id,
        reported_user_id=message.sender_id,
        conversation_id=conversation.id,
        message_id=message.id,
        reason=body.reason.strip(),
        details=body.details.strip() if body.details else None,
        message_snapshot=message.body,
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already reported this message")
    return {"status": "received"}


@router.post("/ws-ticket")
def create_ws_ticket(user: User = Depends(get_current_user)):
    ticket = create_access_token(
        {
            "sub": user.email,
            "user_id": user.id,
            "session_version": user.session_version or 1,
            "purpose": "messaging_ws",
        },
        expires_delta=timedelta(seconds=60),
    )
    return {"ticket": ticket, "expires_in": 60}


@router.websocket("/ws")
async def messaging_socket(socket: WebSocket, ticket: str = Query(default="")):
    try:
        payload = verify_token(ticket)
    except HTTPException:
        await socket.close(code=4401)
        return
    if payload.get("purpose") != "messaging_ws" or not isinstance(payload.get("user_id"), int):
        await socket.close(code=4401)
        return
    db = SessionLocal()
    try:
        user = db.get(User, payload["user_id"])
        if (
            user is None
            or not user.is_active
            or user.suspended_at is not None
            or not token_matches_session(payload, user)
        ):
            await socket.close(code=4401)
            return
        user_id = user.id
    finally:
        db.close()

    await hub.connect(user_id, socket)
    try:
        await socket.send_json({"type": "connected"})
        while True:
            message = await socket.receive_json()
            if message.get("type") == "ping":
                await socket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(user_id, socket)



