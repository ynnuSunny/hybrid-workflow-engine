import imaplib
import sqlite3
import threading
import time

try:
    from .repository import init_db
    from .service import connect_imap
    from .sync import sync_emails
except ImportError:
    from modules.email_receiver.repository import init_db
    from modules.email_receiver.service import connect_imap
    from modules.email_receiver.sync import sync_emails


class EmailListener:
    def __init__(
        self,
        email_address,
        app_password,
        mailbox="INBOX",
        idle_duration=1740,
    ):
        if idle_duration <= 0:
            raise ValueError("IDLE duration must be greater than zero.")

        self.email_address = email_address
        self.app_password = app_password
        self.mailbox = mailbox
        self.idle_duration = idle_duration
        self._stop_event = threading.Event()
        self._state_lock = threading.Lock()
        self._connection_lock = threading.Lock()
        self._connection = None
        self._thread = None
        self._state = "stopped"

    def start(self):
        with self._state_lock:
            if self._thread is not None and self._thread.is_alive():
                return False

            self._stop_event.clear()
            self._state = "connecting"
            self._thread = threading.Thread(
                target=self._run,
                name="hae-email-listener",
                daemon=True,
            )
            self._thread.start()
            print("Listener started.")
            return True

    def stop(self):
        self._stop_event.set()
        self._set_state("stopped")
        with self._connection_lock:
            connection = self._connection

        if connection is not None:
            try:
                connection.shutdown()
            except (OSError, imaplib.IMAP4.error):
                pass

        with self._state_lock:
            thread = self._thread

        if thread is not None and thread is not threading.current_thread():
            thread.join()

    def is_running(self):
        with self._state_lock:
            return self._thread is not None and self._thread.is_alive()

    def get_status(self):
        with self._state_lock:
            thread = self._thread
            state = self._state
        return {
            "email_address": self.email_address,
            "mailbox": self.mailbox,
            "state": state,
            "is_running": thread is not None and thread.is_alive(),
        }

    def _set_state(self, state):
        with self._state_lock:
            self._state = state

    def _set_connection(self, connection):
        with self._connection_lock:
            self._connection = connection

    def _clear_connection(self, connection):
        with self._connection_lock:
            if self._connection is connection:
                self._connection = None

    def _run_sync(self, connection, baseline_only=False):
        result = sync_emails(
            self.email_address,
            self.app_password,
            mailbox=self.mailbox,
            connection=connection,
            baseline_only=baseline_only,
        )

        for email in result.get("_new_emails", []):
            print(
                "New email received:",
                email.get("sender", ""),
                email.get("subject", ""),
            )

        if result.get("_attachments_downloaded", 0):
            print("Attachments downloaded.")

    @staticmethod
    def _is_new_mail(response):
        response_type = response[0]
        if isinstance(response_type, bytes):
            response_type = response_type.decode("ascii", errors="ignore")
        return response_type.upper() in {"EXISTS", "RECENT"}

    def _run(self):
        had_connection_error = False

        try:
            while not self._stop_event.is_set():
                connection = None

                try:
                    self._set_state("connecting")
                    connection = connect_imap(self.email_address, self.app_password)
                    self._set_connection(connection)

                    if had_connection_error:
                        print("Connection re-established.")
                        had_connection_error = False

                    connection.select(self.mailbox, readonly=True)
                    self._run_sync(connection, baseline_only=True)
                    self._set_state("listening")

                    while not self._stop_event.is_set():
                        new_mail_notified = False

                        with connection.idle(duration=self.idle_duration) as idler:
                            for response in idler:
                                if self._stop_event.is_set():
                                    break
                                if self._is_new_mail(response):
                                    new_mail_notified = True
                                    break

                        if new_mail_notified:
                            self._run_sync(connection)
                except (
                    ConnectionError,
                    RuntimeError,
                    OSError,
                    imaplib.IMAP4.error,
                    sqlite3.Error,
                ):
                    if self._stop_event.is_set():
                        break
                    self._set_state("reconnecting")
                    print("Connection error; reconnecting.")
                    had_connection_error = True
                    self._stop_event.wait(5)
                finally:
                    self._clear_connection(connection)
                    if connection is not None:
                        try:
                            connection.logout()
                        except (OSError, imaplib.IMAP4.error):
                            pass
        except Exception:
            self._set_state("failed")
        finally:
            if self._stop_event.is_set():
                self._set_state("stopped")
            print("Listener stopped.")


if __name__ == "__main__":
    from getpass import getpass

    email_address = input("Email address: ")
    app_password = getpass("App password: ")
    init_db()
    listener = EmailListener(email_address, app_password)
    listener.start()

    try:
        while listener.is_running():
            time.sleep(1)
    except KeyboardInterrupt:
        listener.stop()
    finally:
        listener.stop()
