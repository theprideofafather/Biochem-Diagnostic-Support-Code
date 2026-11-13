"""What signing in sends and receives (FR-SEC-1, FR-SEC-2): the email and password, then the token
with the signed-in user's name and role."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models import Role
from app.schemas.common import Text


class LoginRequest(BaseModel):
    email: Text = Field(max_length=320)
    password: Text = Field(max_length=1024)  # Argon2 hashes any length; this only bounds the work


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: Role


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserOut
