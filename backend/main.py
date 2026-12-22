import imaplib

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, SecretStr

from backend.email_receiver import (
    connect_imap,
    extract_email_data,
    fetch_email,
    fetch_email_ids,
)


app = FastAPI(title="Hybrid Automation Engine")


class EmailFetchRequest(BaseModel):
    email_address: str
    app_password: SecretStr
    limit: int = Field(default=5, ge=1, le=50)
    unread_only: bool = False


@app.get("/health")
def health():
    return {"status": "ok"}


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
        emails = []

        for uid in email_ids:
            message = fetch_email(connection, uid)
            if message is not None:
                emails.append({"uid": uid, **extract_email_data(message)})

        return {"count": len(emails), "emails": emails}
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
    finally:
        if connection is not None:
            try:
                connection.logout()
            except (OSError, imaplib.IMAP4.error):
                pass
