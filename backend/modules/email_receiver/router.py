import sqlite3

from fastapi import APIRouter, HTTPException, Query

try:
    from .manager import listener_manager
    from .repository import get_emails
    from .schemas import EmailFetchRequest, ListenerStartRequest
    from .sync import sync_emails
except ImportError:
    from modules.email_receiver.manager import listener_manager
    from modules.email_receiver.repository import get_emails
    from modules.email_receiver.schemas import EmailFetchRequest, ListenerStartRequest
    from modules.email_receiver.sync import sync_emails


router = APIRouter()


@router.post("/api/email/fetch")
def fetch_emails(request: EmailFetchRequest):
    try:
        result = sync_emails(
            request.email_address,
            request.app_password.get_secret_value(),
            limit=request.limit,
            unread_only=request.unread_only,
        )
        return {
            "fetched_count": result["fetched_count"],
            "saved_count": result["saved_count"],
            "skipped_count": result["skipped_count"],
            "emails": result["emails"],
        }
    except ConnectionError as error:
        raise HTTPException(
            status_code=502,
            detail="Unable to connect to the email server.",
        ) from error
    except RuntimeError as error:
        raise HTTPException(
            status_code=502,
            detail="Unable to retrieve emails.",
        ) from error
    except sqlite3.Error as error:
        raise HTTPException(
            status_code=500,
            detail="Unable to save email data.",
        ) from error


@router.get("/api/email/inbox")
def get_inbox(limit: int = Query(default=20, ge=1, le=100)):
    try:
        emails = get_emails(limit)
        return {"count": len(emails), "emails": emails}
    except sqlite3.Error as error:
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve stored emails.",
        ) from error


@router.post("/api/email/listener/start")
def start_email_listener(request: ListenerStartRequest):
    return listener_manager.start_listener(
        request.email_address,
        request.app_password.get_secret_value(),
        mailbox=request.mailbox,
    )


@router.post("/api/email/listener/stop")
def stop_email_listener(
    email_address: str = Query(...),
    mailbox: str = Query(default="INBOX"),
):
    return listener_manager.stop_listener(email_address, mailbox)


@router.get("/api/email/listener/status")
def get_email_listener_status(
    email_address: str = Query(...),
    mailbox: str = Query(default="INBOX"),
):
    return listener_manager.get_status(email_address, mailbox)
