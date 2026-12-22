import imaplib
import sqlite3
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

try:
    from .repository import (
        get_attachments,
        get_email_record,
        get_emails,
        save_attachment_metadata,
        save_email,
        update_attachment_status,
    )
    from .schemas import EmailFetchRequest
    from .service import (
        connect_imap,
        download_attachments,
        extract_email_data,
        fetch_email,
        fetch_email_ids,
    )
except ImportError:
    from modules.email_receiver.repository import (
        get_attachments,
        get_email_record,
        get_emails,
        save_attachment_metadata,
        save_email,
        update_attachment_status,
    )
    from modules.email_receiver.schemas import EmailFetchRequest
    from modules.email_receiver.service import (
        connect_imap,
        download_attachments,
        extract_email_data,
        fetch_email,
        fetch_email_ids,
    )


router = APIRouter()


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


@router.post("/api/email/fetch")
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

            email_record = get_email_record(
                request.email_address,
                "INBOX",
                uid_validity,
                uid,
            )
            if email_record is None:
                raise RuntimeError("Could not find the saved email record.")

            if email_record["attachment_status"] == "completed":
                attachments = get_attachments(email_record["id"])
                attachment_status = "completed"
            else:
                try:
                    attachment_dir = (
                        Path(__file__).resolve().parents[2]
                        / "attachments"
                        / f"email_{email_record['id']}"
                    )
                    downloaded_attachments = download_attachments(
                        message,
                        attachment_dir,
                    )
                    for attachment in downloaded_attachments:
                        attachment["file_path"] = (
                            Path("backend")
                            / "attachments"
                            / f"email_{email_record['id']}"
                            / attachment["saved_filename"]
                        ).as_posix()
                        save_attachment_metadata(
                            email_record["id"],
                            attachment,
                        )
                    update_attachment_status(
                        email_record["id"],
                        "completed",
                    )
                    attachments = get_attachments(email_record["id"])
                    attachment_status = "completed"
                except (RuntimeError, sqlite3.Error):
                    update_attachment_status(email_record["id"], "failed")
                    attachments = get_attachments(email_record["id"])
                    attachment_status = "failed"

            emails.append(
                {
                    "uid": uid,
                    "attachment_status": attachment_status,
                    "attachments": attachments,
                    **email_data,
                }
            )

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
