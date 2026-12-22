import json
import sqlite3
from pathlib import Path


DATABASE_PATH = Path(__file__).resolve().parent / "hae.db"


def init_db():
    connection = sqlite3.connect(DATABASE_PATH)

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
        connection.commit()
    except sqlite3.Error:
        connection.rollback()
        raise
    finally:
        connection.close()


def save_email(account_email, mailbox, uid_validity, uid, email_data):
    connection = sqlite3.connect(DATABASE_PATH)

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


def get_emails(limit=20):
    connection = sqlite3.connect(DATABASE_PATH)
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
        return [dict(row) for row in rows]
    finally:
        connection.close()


if __name__ == "__main__":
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
