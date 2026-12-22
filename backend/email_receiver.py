import imaplib
import ssl
from getpass import getpass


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


if __name__ == "__main__":
    email_address = input("Email address: ")
    app_password = getpass("App password: ")
    connection = None

    try:
        connection = connect_imap(email_address, app_password)
        print("IMAP connection successful.")
        email_ids = fetch_email_ids(connection)
        print("Latest email UIDs:", email_ids)
    except (ConnectionError, RuntimeError) as error:
        print(f"IMAP operation failed: {error}")
    finally:
        if connection is not None:
            try:
                connection.logout()
            except (OSError, imaplib.IMAP4.error):
                print("Failed to close IMAP connection.")
