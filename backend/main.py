import sqlite3
import imaplib
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field, SecretStr

try:
    from backend.database import get_emails, init_db, save_email
    from backend.email_receiver import (
        connect_imap,
        extract_email_data,
        fetch_email,
        fetch_email_ids,
    )
except ImportError:
    from database import get_emails, init_db, save_email
    from email_receiver import (
        connect_imap,
        extract_email_data,
        fetch_email,
        fetch_email_ids,
    )


@asynccontextmanager
async def lifespan(_app):
    init_db()
    yield


app = FastAPI(title="Hybrid Automation Engine", lifespan=lifespan)


class EmailFetchRequest(BaseModel):
    email_address: str
    app_password: SecretStr
    limit: int = Field(default=5, ge=1, le=50)
    unread_only: bool = False


@app.get("/health")
def health():
    return {"status": "ok"}


def get_uid_validity(connection):
    try:
        status, data = connection.response("UIDVALIDITY")
    except imaplib.IMAP4.error as error:
        raise RuntimeError("Could not read the mailbox UIDVALIDITY.") from error

    if status not in ("OK", "UIDVALIDITY") or not data or not data[0]:
        raise RuntimeError("Could not read the mailbox UIDVALIDITY.")

    try:
        uid_validity = int(data[0])
    except (TypeError, ValueError) as error:
        raise RuntimeError("The mailbox UIDVALIDITY is invalid.") from error

    if uid_validity <= 0:
        raise RuntimeError("The mailbox UIDVALIDITY is invalid.")

    return uid_validity


@app.post("/api/email/fetch")
def fetch_emails(request: EmailFetchRequest):
    connection = None

    try:
        connection = connect_imap(
            request.email_address,
            request.app_password.get_secret_value(),
        )
        email_ids = fetch_email_ids(
            connection,
            unread_only=request.unread_only,
            limit=request.limit,
        )
        uid_validity = get_uid_validity(connection)
        fetched_count = 0
        saved_count = 0
        skipped_count = 0
        emails = []

        for uid in email_ids:
            message = fetch_email(connection, uid)
            if message is None:
                skipped_count += 1
                continue

            fetched_count += 1
            email_data = extract_email_data(message)
            emails.append({"uid": uid, **email_data})

            if save_email(
                request.email_address,
                "INBOX",
                uid_validity,
                uid,
                email_data,
            ):
                saved_count += 1
            else:
                skipped_count += 1

        return {
            "fetched_count": fetched_count,
            "saved_count": saved_count,
            "skipped_count": skipped_count,
            "emails": emails,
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
    finally:
        if connection is not None:
            try:
                connection.logout()
            except (OSError, imaplib.IMAP4.error):
                pass


@app.get("/api/email/inbox")
def get_inbox(limit: int = Query(default=20, ge=1, le=100)):
    try:
        emails = get_emails(limit)
        return {"count": len(emails), "emails": emails}
    except sqlite3.Error as error:
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve stored emails.",
        ) from error
