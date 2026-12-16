"""Public representations and independent write contracts."""

import re
from datetime import UTC, date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    AliasChoices,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)


def email_address(value: str) -> str:
    value = value.strip().lower()
    local, sep, domain = value.partition("@")
    if (
        not sep
        or len(local) > 64
        or not re.fullmatch(r"[a-z0-9!#$%&'*+/=?^_\x60{|}~.-]+", local)
        or local.startswith(".")
        or local.endswith(".")
        or ".." in local
        or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", domain)
    ):
        raise ValueError("Invalid email")
    return value


def new_password(value: str) -> str:
    if not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
        raise ValueError("Password must contain a letter and a digit")
    return value


def read_date(value):
    if isinstance(value, str):
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return date.fromisoformat(value)
        if "T" in value:
            moment = datetime.fromisoformat(value)
            if moment.tzinfo:
                return moment.astimezone(UTC).date()
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    raise ValueError("Expected YYYY-MM-DD or an ISO timestamp with offset")


def nonempty(value: str) -> str:
    if not value.strip() or "\0" in value:
        raise ValueError("Expected non-blank text")
    return value


Email = Annotated[str, Field(max_length=254), AfterValidator(email_address)]
Password = Annotated[
    str,
    Field(min_length=8, max_length=1024, json_schema_extra={"format": "password"}),
    AfterValidator(new_password),
]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
ProjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=100)]
Title = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(nonempty)]
Body = Annotated[str, Field(min_length=1, max_length=2000), AfterValidator(nonempty)]
Description = Annotated[str, Field(max_length=2000)]
Due = Annotated[date, BeforeValidator(read_date)]
Role = Literal["owner", "member", "viewer"]
Status = Literal["todo", "in_progress", "done", "cancelled"]
Priority = Literal["low", "medium", "high", "critical"]


class Write(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*")
    @classmethod
    def no_nul(cls, value):
        if isinstance(value, str) and "\0" in value:
            raise ValueError("Invalid character")
        return value


class Patch(Write):
    @model_validator(mode="after")
    def check_fields(self):
        changed = self.model_fields_set - {"version", "current_password"}
        if not changed:
            raise ValueError("Provide at least one field to update")
        for key in changed - {"description", "assignee_id", "due_date"}:
            if getattr(self, key) is None:
                raise ValueError(f"{key} cannot be null")
        return self


class Register(Write):
    model_config = ConfigDict(extra="ignore")
    email: Email
    password: Password
    full_name: FullName


class Login(Write):
    email: Email
    password: str = Field(max_length=1024, json_schema_extra={"format": "password"})


class Refresh(Write):
    refresh_token: str = Field(max_length=4096)


class ProfilePatch(Patch):
    full_name: FullName | None = None
    current_password: str | None = Field(default=None, max_length=1024)
    new_password: Password | None = Field(
        default=None, validation_alias=AliasChoices("new_password", "password")
    )


class Active(Write):
    is_active: bool = Field(strict=True)


class Pair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class Record(BaseModel):
    id: UUID
    created_at: datetime
    updated_at: datetime


class User(Record):
    email: str
    full_name: str
    role: Literal["user", "admin"]
    is_active: bool


class ProjectIn(Write):
    name: ProjectName
    description: Description | None = None


class ProjectPatch(Patch):
    name: ProjectName | None = None
    description: Description | None = None


class Project(Record):
    name: str
    description: str | None
    owner_id: UUID
    is_archived: bool


class RoleIn(Write):
    role: Role


class Invite(RoleIn):
    email: Email


class Member(BaseModel):
    user_id: UUID
    project_id: UUID
    email: str
    full_name: str
    role: Role
    joined_at: datetime


class TaskIn(Write):
    title: Title
    description: str | None = None
    status: Status = "todo"
    priority: Priority = "medium"
    assignee_id: UUID | None = None
    due_date: Due | None = None


class TaskPatch(Patch):
    version: int = Field(strict=True, ge=1)
    title: Title | None = None
    description: str | None = None
    status: Status | None = None
    priority: Priority | None = None
    assignee_id: UUID | None = None
    due_date: Due | None = None


class Task(Record):
    project_id: UUID
    title: str
    description: str | None
    status: Status
    priority: Priority
    assignee_id: UUID | None
    creator_id: UUID
    due_date: date | None
    version: int


class Assignee(BaseModel):
    id: UUID
    full_name: str


class TaskItem(Task):
    assignee: Assignee | None


class CommentIn(Write):
    body: Body


class Comment(Record):
    task_id: UUID
    author_id: UUID
    body: str


class Page[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int
