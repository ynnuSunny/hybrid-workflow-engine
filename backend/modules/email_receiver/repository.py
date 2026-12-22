import sqlite3
from pathlib import Path


try:
    from ...core.database import get_connection
except ImportError:
    from core.database import get_connection


def init_db():
    connection = get_connection()

    try:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS emails (
                id INTEGER PRIMARY KEY,
                account_email TEXT NOT NULL,
                mailbox TEXT NOT NULL,
                uid_validity INTEGER NOT NULL,
                uid TEXT NOT NULL,
                message_id TEXT,
                sender TEXT,
                recipient TEXT,
                subject TEXT,
                date TEXT,
                body TEXT,
                body_content_type TEXT,
                has_attachments INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (account_email, mailbox, uid_validity, uid)
            )
            """
        )
        columns = connection.execute("PRAGMA table_info(emails)").fetchall()
        column_names = {column[1] for column in columns}
        if "attachment_status" not in column_names:
            connection.execute(
                """
                ALTER TABLE emails
                ADD COLUMN attachment_status TEXT NOT NULL DEFAULT 'pending'
                """
            )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS attachments (
                id INTEGER PRIMARY KEY,
                email_id INTEGER NOT NULL,
                part_index INTEGER NOT NULL,
                original_filename TEXT,
                saved_filename TEXT NOT NULL,
                content_type TEXT,
                size_bytes INTEGER NOT NULL,
                file_path TEXT NOT NULL,
                UNIQUE (email_id, part_index),
                FOREIGN KEY (email_id) REFERENCES emails(id) ON DELETE CASCADE
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sync_checkpoints (
                id INTEGER PRIMARY KEY,
                account_email TEXT NOT NULL,
                mailbox TEXT NOT NULL,
                uid_validity INTEGER NOT NULL,
                last_uid TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (account_email, mailbox)
            )
            """
        )
        connection.commit()
    except sqlite3.Error:
        connection.rollback()
        raise
    finally:
        connection.close()


def save_email(account_email, mailbox, uid_validity, uid, email_data):
    connection = get_connection()

    try:
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO emails (
                account_email,
                mailbox,
                uid_validity,
                uid,
                message_id,
                sender,
                recipient,
                subject,
                date,
                body,
                body_content_type,
                has_attachments
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                account_email,
                mailbox,
                uid_validity,
                uid,
                email_data.get("message_id", ""),
                email_data.get("sender", ""),
                email_data.get("recipient", ""),
                email_data.get("subject", ""),
                email_data.get("date", ""),
                email_data.get("body", ""),
                email_data.get("body_content_type", ""),
                int(bool(email_data.get("has_attachments", False))),
            ),
        )
        connection.commit()
        return cursor.rowcount == 1
    except sqlite3.Error:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_email_record(account_email, mailbox, uid_validity, uid):
    connection = get_connection()
    connection.row_factory = sqlite3.Row

    try:
        row = connection.execute(
            """
            SELECT *
            FROM emails
            WHERE account_email = ?
              AND mailbox = ?
              AND uid_validity = ?
              AND uid = ?
            """,
            (account_email, mailbox, uid_validity, uid),
        ).fetchone()
        return dict(row) if row is not None else None
    finally:
        connection.close()


def get_sync_checkpoint(account_email, mailbox):
    connection = get_connection()
    connection.row_factory = sqlite3.Row

    try:
        row = connection.execute(
            """
            SELECT account_email, mailbox, uid_validity, last_uid
            FROM sync_checkpoints
            WHERE account_email = ? AND mailbox = ?
            """,
            (account_email, mailbox),
        ).fetchone()
        return dict(row) if row is not None else None
    finally:
        connection.close()


def save_sync_checkpoint(account_email, mailbox, uid_validity, last_uid):
    connection = get_connection()

    try:
        connection.execute(
            """
            INSERT INTO sync_checkpoints (
                account_email,
                mailbox,
                uid_validity,
                last_uid
            ) VALUES (?, ?, ?, ?)
            ON CONFLICT(account_email, mailbox) DO UPDATE SET
                uid_validity = excluded.uid_validity,
                last_uid = excluded.last_uid,
                updated_at = CURRENT_TIMESTAMP
            """,
            (account_email, mailbox, uid_validity, str(last_uid)),
        )
        connection.commit()
    except sqlite3.Error:
        connection.rollback()
        raise
    finally:
        connection.close()


def update_attachment_status(email_id, attachment_status):
    valid_statuses = {"pending", "completed", "failed"}
    if attachment_status not in valid_statuses:
        raise ValueError("Invalid attachment status.")

    connection = get_connection()

    try:
        connection.execute(
            "UPDATE emails SET attachment_status = ? WHERE id = ?",
            (attachment_status, email_id),
        )
        connection.commit()
    except sqlite3.Error:
        connection.rollback()
        raise
    finally:
        connection.close()


def save_attachment_metadata(email_id, attachment_data):
    file_path = Path(attachment_data.get("file_path", ""))
    if file_path.is_absolute():
        file_path = Path(file_path.name)

    connection = get_connection()

    try:
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO attachments (
                email_id,
                part_index,
                original_filename,
                saved_filename,
                content_type,
                size_bytes,
                file_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                email_id,
                attachment_data["part_index"],
                attachment_data.get("original_filename", ""),
                attachment_data["saved_filename"],
                attachment_data.get("content_type", ""),
                attachment_data["size_bytes"],
                str(file_path),
            ),
        )
        connection.commit()
        return cursor.rowcount == 1
    except sqlite3.Error:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_attachments(email_id):
    connection = get_connection()
    connection.row_factory = sqlite3.Row

    try:
        rows = connection.execute(
            """
            SELECT id, email_id, part_index, original_filename,
                   saved_filename, content_type, size_bytes, file_path
            FROM attachments
            WHERE email_id = ?
            ORDER BY part_index
            """,
            (email_id,),
        ).fetchall()
        attachments = []
        for row in rows:
            attachment = dict(row)
            file_path = Path(attachment["file_path"])
            if file_path.is_absolute():
                attachment["file_path"] = file_path.name
            attachments.append(attachment)
        return attachments
    finally:
        connection.close()


def get_emails(limit=20):
    connection = get_connection()
    connection.row_factory = sqlite3.Row

    try:
        rows = connection.execute(
            """
            SELECT *
            FROM emails
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        emails = []
        for row in rows:
            email = dict(row)
            email["has_attachments"] = bool(email["has_attachments"])
            email["attachments"] = get_attachments(email["id"])
            emails.append(email)
        return emails
    finally:
        connection.close()


if __name__ == "__main__":
    import json

    init_db()

    synthetic_email = {
        "message_id": "<synthetic@example.com>",
        "sender": "sender@example.com",
        "recipient": "recipient@example.com",
        "subject": "Synthetic email",
        "date": "2026-12-22",
        "body": "This is a synthetic email.",
        "body_content_type": "text/plain",
        "has_attachments": False,
    }

    print(
        "First insert:",
        save_email(
            "account@example.com",
            "INBOX",
            12345,
            "1",
            synthetic_email,
        ),
    )
    print(
        "Second insert:",
        save_email(
            "account@example.com",
            "INBOX",
            12345,
            "1",
            synthetic_email,
        ),
    )
    print(json.dumps(get_emails(), indent=2))
