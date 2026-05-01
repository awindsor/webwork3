from __future__ import annotations

import json
import os
import tempfile
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any, TypeVar

import yaml

from .models import (
    Attempt,
    Course,
    Membership,
    ProblemPool,
    ProblemSet,
    SetProblem,
    User,
    UserProblem,
    UserSet,
    from_plain,
    now_utc,
    to_plain,
)


T = TypeVar("T")


class FileStore:
    def __init__(self, root: Path | str = "data") -> None:
        self.root = Path(root)
        self._lock = threading.RLock()

    @property
    def courses_path(self) -> Path:
        return self.root / "courses.yml"

    @property
    def users_path(self) -> Path:
        return self.root / "users.yml"

    @property
    def memberships_path(self) -> Path:
        return self.root / "memberships.yml"

    @property
    def sets_path(self) -> Path:
        return self.root / "sets.yml"

    @property
    def problems_path(self) -> Path:
        return self.root / "problems.yml"

    @property
    def user_sets_path(self) -> Path:
        return self.root / "user_sets.yml"

    @property
    def user_problems_path(self) -> Path:
        return self.root / "user_problems.yml"

    @property
    def pools_path(self) -> Path:
        return self.root / "problem_pools.yml"

    @property
    def settings_path(self) -> Path:
        return self.root / "settings.yml"

    @property
    def attempts_path(self) -> Path:
        return self.root / "attempts.jsonl"

    def initialize(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        for path in [
            self.courses_path,
            self.users_path,
            self.memberships_path,
            self.sets_path,
            self.problems_path,
            self.user_sets_path,
            self.user_problems_path,
            self.pools_path,
            self.settings_path,
        ]:
            if not path.exists():
                self._write_yaml(path, [])
        if not self.attempts_path.exists():
            self.attempts_path.write_text("", encoding="utf-8")

    def list_courses(self) -> list[Course]:
        return self._load_list(self.courses_path, Course)

    def save_courses(self, courses: list[Course]) -> None:
        self._save_list(self.courses_path, courses)

    def list_users(self) -> list[User]:
        return self._load_list(self.users_path, User)

    def save_users(self, users: list[User]) -> None:
        self._save_list(self.users_path, users)

    def list_memberships(self) -> list[Membership]:
        return self._load_list(self.memberships_path, Membership)

    def save_memberships(self, memberships: list[Membership]) -> None:
        self._save_list(self.memberships_path, memberships)

    def list_sets(self) -> list[ProblemSet]:
        return self._load_list(self.sets_path, ProblemSet)

    def save_sets(self, sets: list[ProblemSet]) -> None:
        self._save_list(self.sets_path, sets)

    def list_problems(self) -> list[SetProblem]:
        return self._load_list(self.problems_path, SetProblem)

    def save_problems(self, problems: list[SetProblem]) -> None:
        self._save_list(self.problems_path, problems)

    def list_user_sets(self) -> list[UserSet]:
        return self._load_list(self.user_sets_path, UserSet)

    def save_user_sets(self, user_sets: list[UserSet]) -> None:
        self._save_list(self.user_sets_path, user_sets)

    def list_user_problems(self) -> list[UserProblem]:
        return self._load_list(self.user_problems_path, UserProblem)

    def save_user_problems(self, user_problems: list[UserProblem]) -> None:
        self._save_list(self.user_problems_path, user_problems)

    def list_problem_pools(self) -> list[ProblemPool]:
        return self._load_list(self.pools_path, ProblemPool)

    def save_problem_pools(self, pools: list[ProblemPool]) -> None:
        self._save_list(self.pools_path, pools)

    def settings(self) -> dict[str, Any]:
        value = self._read_yaml(self.settings_path)
        return value if isinstance(value, dict) else {}

    def save_settings(self, settings: dict[str, Any]) -> None:
        self._write_yaml(self.settings_path, settings)

    def list_attempts(self) -> list[Attempt]:
        self.initialize()
        attempts = []
        with self._lock:
            for line in self.attempts_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    attempts.append(from_plain(Attempt, json.loads(line)))
        return attempts

    def append_attempt(self, attempt: Attempt) -> None:
        self.initialize()
        with self._lock:
            with self.attempts_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(to_plain(attempt), sort_keys=True) + "\n")

    def next_id(self, objects: list[Any], field_name: str) -> int:
        values = [int(getattr(obj, field_name)) for obj in objects]
        return max(values, default=0) + 1

    def find_user_by_username(self, username: str) -> User | None:
        username_lc = username.lower()
        return next((u for u in self.list_users() if u.username.lower() == username_lc), None)

    def find_course(self, course_id: int) -> Course | None:
        return next((c for c in self.list_courses() if c.course_id == course_id), None)

    def find_set(self, set_id: int) -> ProblemSet | None:
        return next((s for s in self.list_sets() if s.set_id == set_id), None)

    def find_problem(self, set_problem_id: int) -> SetProblem | None:
        return next((p for p in self.list_problems() if p.set_problem_id == set_problem_id), None)

    def find_user_problem(self, user_problem_id: int) -> UserProblem | None:
        return next(
            (p for p in self.list_user_problems() if p.user_problem_id == user_problem_id), None
        )

    def find_user_set(self, course_id: int, set_id: int, user_id: int) -> UserSet | None:
        return next(
            (
                us
                for us in self.list_user_sets()
                if us.course_id == course_id and us.set_id == set_id and us.user_id == user_id
            ),
            None,
        )

    def find_membership(self, course_id: int, user_id: int) -> Membership | None:
        return next(
            (
                m
                for m in self.list_memberships()
                if m.course_id == course_id and m.user_id == user_id
            ),
            None,
        )

    def memberships_for_user(self, user_id: int) -> list[Membership]:
        return [m for m in self.list_memberships() if m.user_id == user_id]

    def courses_for_user(self, user_id: int) -> list[Course]:
        course_ids = {m.course_id for m in self.memberships_for_user(user_id)}
        return [c for c in self.list_courses() if c.course_id in course_ids and c.visible]

    def sets_for_course(self, course_id: int) -> list[ProblemSet]:
        return [s for s in self.list_sets() if s.course_id == course_id]

    def problems_for_set(self, set_id: int) -> list[SetProblem]:
        return sorted(
            [p for p in self.list_problems() if p.set_id == set_id],
            key=lambda p: p.problem_number,
        )

    def user_problems_for_user_set(
        self, course_id: int, set_id: int, user_id: int
    ) -> list[UserProblem]:
        return [
            p
            for p in self.list_user_problems()
            if p.course_id == course_id and p.set_id == set_id and p.user_id == user_id
        ]

    def upsert_course(self, course: Course) -> Course:
        courses = self.list_courses()
        if course.course_id == 0:
            course = replace(course, course_id=self.next_id(courses, "course_id"))
        courses = [c for c in courses if c.course_id != course.course_id] + [course]
        self.save_courses(sorted(courses, key=lambda c: c.course_id))
        return course

    def upsert_user(self, user: User) -> User:
        users = self.list_users()
        if user.user_id == 0:
            user = replace(user, user_id=self.next_id(users, "user_id"))
        users = [u for u in users if u.user_id != user.user_id] + [user]
        self.save_users(sorted(users, key=lambda u: u.user_id))
        return user

    def upsert_set(self, problem_set: ProblemSet) -> ProblemSet:
        sets = self.list_sets()
        if problem_set.set_id == 0:
            problem_set = replace(problem_set, set_id=self.next_id(sets, "set_id"))
        sets = [s for s in sets if s.set_id != problem_set.set_id] + [problem_set]
        self.save_sets(sorted(sets, key=lambda s: (s.course_id, s.set_id)))
        return problem_set

    def upsert_problem(self, problem: SetProblem) -> SetProblem:
        problems = self.list_problems()
        if problem.set_problem_id == 0:
            problem = replace(problem, set_problem_id=self.next_id(problems, "set_problem_id"))
        problems = [p for p in problems if p.set_problem_id != problem.set_problem_id] + [problem]
        self.save_problems(sorted(problems, key=lambda p: (p.set_id, p.problem_number)))
        return problem

    def update_user_problem_status(self, user_problem_id: int, status: float) -> UserProblem:
        user_problems = self.list_user_problems()
        updated = None
        output = []
        for problem in user_problems:
            if problem.user_problem_id == user_problem_id:
                updated = replace(problem, status=status)
                output.append(updated)
            else:
                output.append(problem)
        if updated is None:
            raise KeyError(f"No user problem with id {user_problem_id}")
        self.save_user_problems(output)
        return updated

    def record_attempt(
        self,
        *,
        user_problem: UserProblem,
        status_after: float,
        answers: dict[str, Any],
        renderer_flags: dict[str, Any],
    ) -> Attempt:
        attempts = self.list_attempts()
        attempt = Attempt(
            attempt_id=self.next_id(attempts, "attempt_id"),
            course_id=user_problem.course_id,
            set_id=user_problem.set_id,
            set_problem_id=user_problem.set_problem_id,
            user_id=user_problem.user_id,
            seed=user_problem.seed,
            submitted_at=now_utc(),
            status_before=user_problem.status,
            status_after=status_after,
            answers=answers,
            renderer_flags=renderer_flags,
        )
        self.append_attempt(attempt)
        self.update_user_problem_status(user_problem.user_problem_id, status_after)
        return attempt

    def _load_list(self, path: Path, cls: type[T]) -> list[T]:
        data = self._read_yaml(path)
        if data is None:
            return []
        if not isinstance(data, list):
            raise ValueError(f"{path} must contain a YAML list")
        return [from_plain(cls, item) for item in data]

    def _save_list(self, path: Path, values: list[Any]) -> None:
        self._write_yaml(path, [to_plain(v) for v in values])

    def _read_yaml(self, path: Path) -> Any:
        self.initialize_parent(path)
        if not path.exists():
            return None
        with self._lock:
            content = path.read_text(encoding="utf-8")
        if not content.strip():
            return None
        return yaml.safe_load(content)

    def _write_yaml(self, path: Path, value: Any) -> None:
        self.initialize_parent(path)
        text = yaml.safe_dump(value, sort_keys=False, allow_unicode=False)
        atomic_write(path, text)

    def initialize_parent(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)

