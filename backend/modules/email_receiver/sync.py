import imaplib
import sqlite3
from pathlib import Path

try:
    from .repository import (
        get_attachments,
        get_email_record,
        get_sync_checkpoint,
        save_attachment_metadata,
        save_email,
        save_sync_checkpoint,
        update_attachment_status,
    )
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
        get_sync_checkpoint,
        save_attachment_metadata,
        save_email,
        save_sync_checkpoint,
        update_attachment_status,
    )
    from modules.email_receiver.service import (
        connect_imap,
        download_attachments,
        extract_email_data,
        fetch_email,
        fetch_email_ids,
    )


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


def _process_attachments(message, email_id):
    try:
        attachment_dir = (
            Path(__file__).resolve().parents[2]
            / "attachments"
            / f"email_{email_id}"
        )
        downloaded_attachments = download_attachments(message, attachment_dir)

        for attachment in downloaded_attachments:
            attachment["file_path"] = (
                Path("backend")
                / "attachments"
                / f"email_{email_id}"
                / attachment["saved_filename"]
            ).as_posix()
            save_attachment_metadata(email_id, attachment)

        update_attachment_status(email_id, "completed")
        return get_attachments(email_id), "completed", len(downloaded_attachments)
    except (RuntimeError, sqlite3.Error):
        update_attachment_status(email_id, "failed")
        return get_attachments(email_id), "failed", 0


def sync_emails(
    email_address,
    app_password,
    limit=50,
    unread_only=False,
    mailbox="INBOX",
    connection=None,
    baseline_only=False,
):
    if limit < 1:
        raise ValueError("The synchronization limit must be at least 1.")

    owns_connection = connection is None

    try:
        if owns_connection:
            connection = connect_imap(email_address, app_password)
        all_uids = fetch_email_ids(
            connection,
            mailbox=mailbox,
            unread_only=unread_only,
            limit=None,
        )
        uid_validity = get_uid_validity(connection)
        checkpoint = get_sync_checkpoint(email_address, mailbox)

        if (
            baseline_only
            and (
                checkpoint is None
                or checkpoint["uid_validity"] != uid_validity
            )
        ):
            last_uid = max((int(uid) for uid in all_uids), default=0)
            save_sync_checkpoint(
                email_address,
                mailbox,
                uid_validity,
                last_uid,
            )
            return {
                "fetched_count": 0,
                "saved_count": 0,
                "skipped_count": 0,
                "emails": [],
                "_new_emails": [],
                "_attachments_downloaded": 0,
            }

        stored_records = {}
        for uid in all_uids:
            stored_records[uid] = get_email_record(
                email_address,
                mailbox,
                uid_validity,
                uid,
            )

        if checkpoint is None or checkpoint["uid_validity"] != uid_validity:
            pending_uids = list(all_uids)
        else:
            last_uid = int(checkpoint["last_uid"])
            pending_uids = [
                uid
                for uid in all_uids
                if int(uid) > last_uid
                or (
                    stored_records[uid] is not None
                    and stored_records[uid]["attachment_status"] != "completed"
                )
            ]

        pending_uids.sort(key=int)

        fetched_count = 0
        saved_count = 0
        skipped_count = len(all_uids) - len(pending_uids)
        emails = []
        new_emails = []
        attachments_downloaded = 0

        for batch_start in range(0, len(pending_uids), limit):
            batch = pending_uids[batch_start : batch_start + limit]
            for uid in batch:
                message = fetch_email(connection, uid)
                if message is None:
                    skipped_count += 1
                    continue

                fetched_count += 1
                email_data = extract_email_data(message)

                if save_email(
                    email_address,
                    mailbox,
                    uid_validity,
                    uid,
                    email_data,
                ):
                    saved_count += 1
                    is_new_email = True
                else:
                    is_new_email = False

                email_record = get_email_record(
                    email_address,
                    mailbox,
                    uid_validity,
                    uid,
                )
                if email_record is None:
                    raise RuntimeError("Could not find the saved email record.")

                if email_record["attachment_status"] == "completed":
                    attachments = get_attachments(email_record["id"])
                    attachment_status = "completed"
                    downloaded_count = 0
                else:
                    attachments, attachment_status, downloaded_count = _process_attachments(
                        message,
                        email_record["id"],
                    )

                attachments_downloaded += downloaded_count

                email_response = {
                    "uid": uid,
                    "attachment_status": attachment_status,
                    "attachments": attachments,
                    **email_data,
                }
                emails.append(email_response)

                if is_new_email:
                    new_emails.append(email_response)

                if attachment_status != "completed":
                    break

                save_sync_checkpoint(
                    email_address,
                    mailbox,
                    uid_validity,
                    uid,
                )

        return {
            "fetched_count": fetched_count,
            "saved_count": saved_count,
            "skipped_count": skipped_count,
            "emails": emails,
            "_new_emails": new_emails,
            "_attachments_downloaded": attachments_downloaded,
        }
    finally:
        if owns_connection and connection is not None:
            try:
                connection.logout()
            except (OSError, imaplib.IMAP4.error):
                pass
