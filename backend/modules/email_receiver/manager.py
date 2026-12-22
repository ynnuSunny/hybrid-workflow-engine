import threading

try:
    from .listener import EmailListener
except ImportError:
    from modules.email_receiver.listener import EmailListener


class ListenerManager:
    def __init__(self):
        self._listeners = {}
        self._lock = threading.RLock()

    @staticmethod
    def _key(email_address, mailbox):
        return email_address.strip().lower(), mailbox.strip().upper()

    def start_listener(self, email_address, app_password, mailbox="INBOX"):
        key = self._key(email_address, mailbox)

        with self._lock:
            listener = self._listeners.get(key)
            if listener is not None and listener.is_running():
                status = listener.get_status()
                status["started"] = False
                return status

            listener = EmailListener(
                email_address,
                app_password,
                mailbox=mailbox,
            )
            self._listeners[key] = listener
            listener.start()
            status = listener.get_status()
            status["started"] = True
            return status

    def stop_listener(self, email_address, mailbox="INBOX"):
        key = self._key(email_address, mailbox)

        with self._lock:
            listener = self._listeners.get(key)

        if listener is None:
            return {
                "email_address": email_address,
                "mailbox": mailbox,
                "state": "stopped",
                "is_running": False,
                "stopped": False,
            }

        listener.stop()
        status = listener.get_status()
        status["stopped"] = True

        with self._lock:
            if self._listeners.get(key) is listener:
                del self._listeners[key]

        return status

    def get_status(self, email_address, mailbox="INBOX"):
        key = self._key(email_address, mailbox)

        with self._lock:
            listener = self._listeners.get(key)

        if listener is None:
            return {
                "email_address": email_address,
                "mailbox": mailbox,
                "state": "stopped",
                "is_running": False,
            }

        return listener.get_status()

    def stop_all(self):
        with self._lock:
            listeners = list(self._listeners.values())

        for listener in listeners:
            listener.stop()

        with self._lock:
            self._listeners.clear()


listener_manager = ListenerManager()
