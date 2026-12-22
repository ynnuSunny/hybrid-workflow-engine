import imaplib
import json
import re
import ssl
from email import policy
from email.parser import BytesParser
from getpass import getpass
from pathlib import Path


def connect_imap(
    email_address,
    app_password,
    host="imap.gmail.com",
    port=993,
):
    ssl_context = ssl.create_default_context()

    try:
        connection = imaplib.IMAP4_SSL(
            host,
            port,
            ssl_context=ssl_context,
            timeout=30,
        )
        connection.login(email_address, app_password)
        return connection
    except (imaplib.IMAP4.error, OSError) as error:
        raise ConnectionError(
            "Could not connect to or authenticate with the IMAP server."
        ) from error


def fetch_email_ids(connection, mailbox="INBOX", unread_only=False, limit=10):
    try:
        status, _ = connection.select(mailbox, readonly=True)
        if status != "OK":
            raise imaplib.IMAP4.error(f"Could not select mailbox: {mailbox}")

        search_criteria = "UNSEEN" if unread_only else "ALL"
        status, data = connection.uid("SEARCH", None, search_criteria)
        if status != "OK":
            raise imaplib.IMAP4.error("Could not search the mailbox")
    except imaplib.IMAP4.error as error:
        raise RuntimeError("Could not fetch email UIDs from the mailbox.") from error

    if not data or not data[0]:
        return []

    uids = [uid.decode("ascii") for uid in data[0].split()]
    return list(reversed(uids))[:limit]


def fetch_email(connection, uid):
    try:
        status, data = connection.uid("FETCH", uid, "(BODY.PEEK[])")
        if status != "OK":
            raise imaplib.IMAP4.error(f"Could not fetch email UID: {uid}")
    except imaplib.IMAP4.error as error:
        raise RuntimeError("Could not fetch the email.") from error

    raw_email = None
    for response in data or []:
        if isinstance(response, tuple) and len(response) > 1:
            if isinstance(response[1], bytes):
                raw_email = response[1]
                break

    if raw_email is None:
        return None

    return BytesParser(policy=policy.default).parsebytes(raw_email)


def extract_email_data(message):
    body_part = message.get_body(preferencelist=("plain", "html"))
    body = ""
    body_content_type = ""

    if body_part is not None:
        body = str(body_part.get_content())
        body_content_type = body_part.get_content_type()

    return {
        "sender": str(message.get("From", "")),
        "recipient": str(message.get("To", "")),
        "subject": str(message.get("Subject", "")),
        "date": str(message.get("Date", "")),
        "message_id": str(message.get("Message-ID", "")),
        "body": body,
        "body_content_type": body_content_type,
        "has_attachments": any(message.iter_attachments()),
    }


def download_attachments(message, output_dir):
    output_path = Path(output_dir)

    try:
        output_path.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise RuntimeError("Could not create the attachment directory.") from error

    saved_attachments = []
    max_size = 25 * 1024 * 1024
    reserved_names = {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "COM1",
        "COM2",
        "COM3",
        "COM4",
        "COM5",
        "COM6",
        "COM7",
        "COM8",
        "COM9",
        "LPT1",
        "LPT2",
        "LPT3",
        "LPT4",
        "LPT5",
        "LPT6",
        "LPT7",
        "LPT8",
        "LPT9",
    }

    for index, attachment in enumerate(message.iter_attachments(), start=1):
        original_filename = attachment.get_filename() or ""
        safe_filename = re.sub(
            r'[<>:"/\\|?*\x00-\x1f]',
            "_",
            original_filename,
        ).strip(" .")

        if not safe_filename:
            safe_filename = f"attachment_{index}"

        if Path(safe_filename).stem.upper() in reserved_names:
            safe_filename = f"_{safe_filename}"

        content = attachment.get_payload(decode=True)
        if content is None:
            continue

        if len(content) > max_size:
            continue

        stable_filename = f"{index}_{safe_filename}"
        candidate = output_path / stable_filename

        if candidate.exists() and not candidate.is_file():
            raise RuntimeError(f"Attachment path is not a file: {stable_filename}")

        if not candidate.exists():
            try:
                candidate.write_bytes(content)
            except OSError as error:
                raise RuntimeError(
                    f"Could not save attachment: {stable_filename}"
                ) from error

        saved_attachments.append(
            {
                "part_index": index,
                "original_filename": original_filename,
                "saved_filename": candidate.name,
                "content_type": attachment.get_content_type(),
                "size_bytes": len(content),
                "file_path": str(candidate),
            }
        )

    return saved_attachments


if __name__ == "__main__":
    email_address = input("Email address: ")
    app_password = getpass("App password: ")
    connection = None

    try:
        connection = connect_imap(email_address, app_password)
        print("IMAP connection successful.")
        email_ids = fetch_email_ids(connection)
        print("Latest email UIDs:", email_ids)
        if email_ids:
            email = fetch_email(connection, email_ids[0])
            if email is None:
                print("The latest email could not be found.")
            else:
                email_data = extract_email_data(email)
                print(json.dumps(email_data, indent=2))
                attachment_dir = f"backend/attachments/{email_ids[0]}"
                attachments = download_attachments(email, attachment_dir)
                print(json.dumps(attachments, indent=2))
        else:
            print("The mailbox is empty.")
    except (ConnectionError, RuntimeError) as error:
        print(f"IMAP operation failed: {error}")
    finally:
        if connection is not None:
            try:
                connection.logout()
            except (OSError, imaplib.IMAP4.error):
                print("Failed to close IMAP connection.")
