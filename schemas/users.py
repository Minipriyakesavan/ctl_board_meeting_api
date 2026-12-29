from datetime import date

from pydantic import BaseModel, Field


class SignIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    email: str | None = Field(default=None, max_length=254)
    user_id: str | None = Field(default=None, max_length=32)  # while the person has no email


class ChangePassword(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


class ChangeEmail(BaseModel):
    email: str = Field(max_length=254)
    current_password: str = Field(max_length=256)


class NewUser(BaseModel):
    name: str = Field(max_length=128)
    email: str = Field(max_length=254)
    password: str | None = Field(default=None, max_length=256)  # empty = DEFAULT_USER_PASSWORD


class EditUser(BaseModel):
    name: str | None = Field(default=None, max_length=128)
    email: str | None = Field(default=None, max_length=254)  # "" clears it
    votes: bool | None = None  # votes at board meetings (counts for quorum)


class EditProfile(BaseModel):
    # Only fields sent are changed; "" (or null for the date) clears one.
    phone: str | None = Field(default=None, max_length=40)
    company: str | None = Field(default=None, max_length=128)
    committees: str | None = Field(default=None, max_length=256)
    joined_board: date | None = None
    about: str | None = Field(default=None, max_length=2000)


class ResetPassword(BaseModel):
    password: str | None = Field(default=None, max_length=256)  # empty = DEFAULT_USER_PASSWORD


class Confirm(BaseModel):
    confirmed: bool = False
