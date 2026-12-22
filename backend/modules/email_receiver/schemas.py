from pydantic import BaseModel, Field, SecretStr


class EmailFetchRequest(BaseModel):
    email_address: str
    app_password: SecretStr
    limit: int = Field(default=5, ge=1, le=50)
    unread_only: bool = False


class ListenerStartRequest(BaseModel):
    email_address: str
    app_password: SecretStr
    mailbox: str = "INBOX"
