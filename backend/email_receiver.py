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


if __name__ == "__main__":
    email_address = input("Email address: ")
    app_password = getpass("App password: ")
    connection = None

    try:
        connection = connect_imap(email_address, app_password)
        print("IMAP connection successful.")
    except ConnectionError as error:
        print(f"IMAP connection failed: {error}")
    finally:
        if connection is not None:
            connection.logout()
