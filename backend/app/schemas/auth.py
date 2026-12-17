import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator, model_validator


class UserCreate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    username: str | None = Field(default=None, min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")
    email: EmailStr = Field(max_length=255)
    password: SecretStr = Field(min_length=8, max_length=128)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value):
        if not value or not value.strip() or not value.isprintable():
            raise ValueError("Enter a valid name")
        return value.strip()

    @model_validator(mode="after")
    def require_name(self):
        if bool(self.name) == bool(self.username):
            raise ValueError("Provide a name or username")
        return self

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str | None) -> str | None:
        return value.lower() if value else None


class RegistrationChallenge(BaseModel):
    registration_id: uuid.UUID


class RegistrationSent(RegistrationChallenge):
    expires_in: int
    resend_in: int


class VerifyRegistration(RegistrationChallenge):
    otp: str = Field(pattern=r"^[0-9]{6}$", repr=False)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class GoogleLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    credential: SecretStr = Field(min_length=1, max_length=8192)


class UserRead(BaseModel):
    id: uuid.UUID
    username: str
    email: EmailStr
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
