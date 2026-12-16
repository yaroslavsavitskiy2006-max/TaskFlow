from typing import NoReturn

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException


class Detail(BaseModel):
    field: str
    issue: str


class Error(BaseModel):
    code: str
    message: str
    details: list[Detail] | None = None


class ErrorBody(BaseModel):
    error: Error


ERRORS = {
    400: ("bad_request", "Некорректный запрос"),
    401: ("unauthorized", "Требуется действующий токен"),
    403: ("forbidden", "Недостаточно прав"),
    404: ("not_found", "Ресурс не найден"),
    405: ("method_not_allowed", "Метод не поддерживается"),
    409: ("conflict", "Конфликт состояния ресурса"),
    413: ("payload_too_large", "Превышен размер тела запроса"),
    422: ("validation_error", "Некорректные данные запроса"),
    429: ("rate_limited", "Слишком много попыток входа"),
    500: ("internal_error", "Внутренняя ошибка сервиса"),
    503: ("unavailable", "База данных недоступна"),
}


class Problem(Exception):
    def __init__(self, status: int, code=None, message=None, *, details=None, headers=None):
        default_code, default_text = ERRORS.get(status, ERRORS[400])
        self.status = status
        self.error = Error(
            code=code or default_code, message=message or default_text, details=details
        )
        self.headers = headers or ({"WWW-Authenticate": "Bearer"} if status == 401 else {})

    def response(self):
        return JSONResponse(
            {"error": self.error.model_dump(exclude_none=True)}, self.status, headers=self.headers
        )


def invalid(field: str, issue: str = "invalid_value") -> NoReturn:
    raise Problem(422, details=[Detail(field=field, issue=issue)])


def required(row):
    if row is None:
        raise Problem(404)
    return row


def install_handlers(app: FastAPI):
    @app.exception_handler(Problem)
    async def known(_: Request, exc: Problem):
        return exc.response()

    @app.exception_handler(HTTPException)
    async def http(_: Request, exc: HTTPException):
        return Problem(exc.status_code, headers=exc.headers).response()

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError):
        details = []
        for err in exc.errors():
            if err["type"] == "json_invalid":
                return Problem(400).response()
            location = ".".join(map(str, err["loc"][1:])) or err["loc"][0]
            if (
                location == "body"
                and err["type"] == "missing"
                and request.url.path.endswith("/auth/register")
            ):
                details.extend(
                    Detail(field=f, issue="missing") for f in ("email", "password", "full_name")
                )
            else:
                issue = "invalid_format" if err["type"] == "value_error" else err["type"]
                details.append(Detail(field=location, issue=issue))
        return Problem(422, details=details).response()
