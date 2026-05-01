from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields, is_dataclass
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, TypeVar, get_args, get_origin


class Role(StrEnum):
    COURSE_ADMIN = "course_admin"
    INSTRUCTOR = "instructor"
    TA = "ta"
    STUDENT = "student"


class SetType(StrEnum):
    HOMEWORK = "HW"
    QUIZ = "QUIZ"
    REVIEW = "REVIEW"


@dataclass(slots=True)
class Course:
    course_id: int
    course_name: str
    visible: bool = True
    course_dates: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class User:
    user_id: int
    username: str
    email: str = ""
    first_name: str = ""
    last_name: str = ""
    student_id: str = ""
    is_admin: bool = False
    password_hash: str = ""

    @property
    def display_name(self) -> str:
        name = f"{self.first_name} {self.last_name}".strip()
        return name or self.username


@dataclass(slots=True)
class Membership:
    membership_id: int
    course_id: int
    user_id: int
    role: str = Role.STUDENT.value
    section: str = ""
    recitation: str = ""


@dataclass(slots=True)
class ProblemSet:
    set_id: int
    course_id: int
    set_name: str
    set_type: str = SetType.HOMEWORK.value
    set_visible: bool = True
    set_dates: dict[str, Any] = field(default_factory=dict)
    set_params: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SetProblem:
    set_problem_id: int
    course_id: int
    set_id: int
    problem_number: int
    problem_params: dict[str, Any] = field(default_factory=dict)

    @property
    def file_path(self) -> str:
        return str(self.problem_params.get("file_path") or "")

    @property
    def weight(self) -> float:
        return float(self.problem_params.get("weight") or 1)


@dataclass(slots=True)
class UserSet:
    user_set_id: int
    course_id: int
    set_id: int
    user_id: int
    set_version: int = 1
    set_visible: bool | None = None
    set_dates: dict[str, Any] = field(default_factory=dict)
    set_params: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class UserProblem:
    user_problem_id: int
    course_id: int
    set_id: int
    set_problem_id: int
    user_id: int
    seed: int
    status: float = 0.0
    problem_version: int = 1
    problem_params: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ProblemPool:
    problem_pool_id: int
    course_id: int
    pool_name: str
    problems: list[dict[str, Any]] = field(default_factory=list)


@dataclass(slots=True)
class Attempt:
    attempt_id: int
    course_id: int
    set_id: int
    set_problem_id: int
    user_id: int
    seed: int
    submitted_at: str
    status_before: float
    status_after: float
    answers: dict[str, Any] = field(default_factory=dict)
    renderer_flags: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RenderRequest:
    sourceFilePath: str
    problemSeed: int = 1234
    permissionLevel: int = 0
    outputFormat: str = "ww3"
    answerPrefix: str = ""
    showHints: bool = False
    showSolutions: bool = False
    showPreviewButton: bool = False
    showCheckAnswersButton: bool = False
    showCorrectAnswersButton: bool = False
    submitted_answers: dict[str, Any] = field(default_factory=dict)

    def form_fields(self) -> dict[str, str]:
        fields_ = {
            "sourceFilePath": self.sourceFilePath,
            "problemSeed": str(self.problemSeed),
            "permissionLevel": str(self.permissionLevel),
            "outputFormat": self.outputFormat,
            "answerPrefix": self.answerPrefix,
            "showHints": bool_string(self.showHints),
            "showSolutions": bool_string(self.showSolutions),
            "showPreviewButton": bool_string(self.showPreviewButton),
            "showCheckAnswersButton": bool_string(self.showCheckAnswersButton),
            "showCorrectAnswersButton": bool_string(self.showCorrectAnswersButton),
        }
        fields_.update({str(k): str(v) for k, v in self.submitted_answers.items()})
        return fields_


@dataclass(slots=True)
class SubmitButton:
    name: str
    value: str


@dataclass(slots=True)
class RenderResult:
    problem_text: str = ""
    answer_template: str = ""
    submit_buttons: list[SubmitButton] = field(default_factory=list)
    score_summary: str = ""
    flags: dict[str, Any] = field(default_factory=dict)
    resources: dict[str, list[str]] = field(default_factory=lambda: {"css": [], "js": []})
    errors: list[str] = field(default_factory=list)


T = TypeVar("T")


def now_utc() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def bool_string(value: bool) -> str:
    return "1" if value else "0"


def to_plain(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, list):
        return [to_plain(item) for item in value]
    if isinstance(value, dict):
        return {key: to_plain(item) for key, item in value.items()}
    return value


def from_plain(cls: type[T], value: dict[str, Any]) -> T:
    kwargs = {}
    for f in fields(cls):
        if f.name not in value:
            continue
        kwargs[f.name] = _coerce_field(f.type, value[f.name])
    return cls(**kwargs)


def _coerce_field(field_type: Any, value: Any) -> Any:
    origin = get_origin(field_type)
    if origin is None:
        if isinstance(field_type, type) and issubclass(field_type, StrEnum):
            return field_type(value).value
        return value
    if origin is list:
        return list(value or [])
    if origin is dict:
        return dict(value or {})
    if type(None) in get_args(field_type):
        return value
    return value


def merge_user_problem(
    set_problem: SetProblem, user_problem: UserProblem, user_set: UserSet
) -> dict[str, Any]:
    if set_problem.set_problem_id != user_problem.set_problem_id:
        raise ValueError("UserProblem is not related to the SetProblem")
    if user_set.user_id != user_problem.user_id or user_set.set_id != user_problem.set_id:
        raise ValueError("UserProblem is not related to the UserSet")

    params = dict(set_problem.problem_params)
    params.update({k: v for k, v in user_problem.problem_params.items() if v is not None})
    return {
        "course_id": set_problem.course_id,
        "set_id": set_problem.set_id,
        "set_problem_id": set_problem.set_problem_id,
        "user_problem_id": user_problem.user_problem_id,
        "user_id": user_problem.user_id,
        "problem_number": set_problem.problem_number,
        "seed": user_problem.seed,
        "status": user_problem.status,
        "problem_version": user_problem.problem_version,
        "problem_params": params,
    }

