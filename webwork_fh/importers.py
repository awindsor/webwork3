from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Any

from .models import Course, Membership, ProblemSet, SetProblem, SetType, User, UserProblem, UserSet
from .storage import FileStore


def import_sample_data(source_dir: Path, store: FileStore) -> None:
    store.initialize()

    courses = _import_courses(source_dir / "courses.csv")
    users, memberships = _import_users_and_memberships(source_dir / "students.csv", courses)
    sets = []
    sets.extend(_import_sets(source_dir / "hw_sets.csv", courses, SetType.HOMEWORK.value, 1))
    sets.extend(_import_sets(source_dir / "quizzes.csv", courses, SetType.QUIZ.value, len(sets) + 1))
    sets.extend(_import_sets(source_dir / "review_sets.csv", courses, SetType.REVIEW.value, len(sets) + 1))
    problems = _import_problems(source_dir / "problems.csv", courses, sets)
    user_sets = _import_user_sets(source_dir / "user_sets.csv", courses, users, sets)
    user_problems = _import_user_problems(
        source_dir / "user_problems.csv", courses, users, sets, problems
    )

    store.save_courses(courses)
    store.save_users(users)
    store.save_memberships(memberships)
    store.save_sets(sets)
    store.save_problems(problems)
    store.save_user_sets(user_sets)
    store.save_user_problems(user_problems)
    store.save_settings({"renderer_url": "http://localhost:3001/renderer/render-api"})


def _import_courses(path: Path) -> list[Course]:
    courses = []
    for idx, row in enumerate(_rows(path), start=1):
        courses.append(
            Course(
                course_id=idx,
                course_name=row["course_name"],
                visible=_truthy(row.get("visible", "1")),
                course_dates={
                    "start": row.get("COURSE_DATES:start", ""),
                    "end": row.get("COURSE_DATES:end", ""),
                },
            )
        )
    return courses


def _import_users_and_memberships(
    path: Path, courses: list[Course]
) -> tuple[list[User], list[Membership]]:
    course_ids = {course.course_name: course.course_id for course in courses}
    users_by_username: dict[str, User] = {}
    memberships: list[Membership] = []
    next_membership_id = 1
    for row in _rows(path):
        username = row["username"]
        if username not in users_by_username:
            users_by_username[username] = User(
                user_id=len(users_by_username) + 1,
                username=username,
                email=row.get("email", ""),
                first_name=row.get("first_name", ""),
                last_name=row.get("last_name", ""),
                student_id=row.get("student_id", ""),
                is_admin=False,
            )
        course_id = course_ids.get(row["course_name"])
        if course_id is None:
            continue
        memberships.append(
            Membership(
                membership_id=next_membership_id,
                course_id=course_id,
                user_id=users_by_username[username].user_id,
                role=row.get("role") or "student",
                section=row.get("section", ""),
                recitation=row.get("recitation", ""),
            )
        )
        next_membership_id += 1

    users = list(users_by_username.values())
    users.append(
        User(
            user_id=len(users) + 1,
            username="admin",
            email="admin@example.invalid",
            first_name="Site",
            last_name="Admin",
            is_admin=True,
        )
    )
    return users, memberships


def _import_sets(
    path: Path, courses: list[Course], set_type: str, first_id: int
) -> list[ProblemSet]:
    if not path.exists():
        return []
    course_ids = {course.course_name: course.course_id for course in courses}
    imported = []
    for row in _rows(path):
        course_id = course_ids.get(row["course_name"])
        if course_id is None:
            continue
        imported.append(
            ProblemSet(
                set_id=first_id + len(imported),
                course_id=course_id,
                set_name=row["set_name"],
                set_type=set_type,
                set_visible=_truthy(row.get("set_visible", "1")),
                set_dates=_prefixed(row, "SET_DATES:"),
                set_params=_prefixed(row, "SET_PARAMS:"),
            )
        )
    return imported


def _import_problems(
    path: Path, courses: list[Course], sets: list[ProblemSet]
) -> list[SetProblem]:
    course_ids = {course.course_name: course.course_id for course in courses}
    set_lookup = {(s.course_id, s.set_name): s.set_id for s in sets}
    problems = []
    for row in _rows(path):
        course_id = course_ids.get(row["course_name"])
        set_id = set_lookup.get((course_id, row["set_name"]))
        if course_id is None or set_id is None:
            continue
        problem_params = _prefixed(row, "PROBLEM_PARAMS:")
        if not problem_params.get("file_path") and problem_params.get("library_id"):
            problem_params["file_path"] = f"Library/problem-{problem_params['library_id']}.pg"
        problems.append(
            SetProblem(
                set_problem_id=len(problems) + 1,
                course_id=course_id,
                set_id=set_id,
                problem_number=int(row["problem_number"]),
                problem_params=problem_params,
            )
        )
    return problems


def _import_user_sets(
    path: Path, courses: list[Course], users: list[User], sets: list[ProblemSet]
) -> list[UserSet]:
    course_ids = {course.course_name: course.course_id for course in courses}
    user_ids = {user.username: user.user_id for user in users}
    set_lookup = {(s.course_id, s.set_name): s.set_id for s in sets}
    user_sets = []
    for row in _rows(path):
        course_id = course_ids.get(row["course_name"])
        user_id = user_ids.get(row["username"])
        set_id = set_lookup.get((course_id, row["set_name"]))
        if course_id is None or user_id is None or set_id is None:
            continue
        user_sets.append(
            UserSet(
                user_set_id=len(user_sets) + 1,
                course_id=course_id,
                set_id=set_id,
                user_id=user_id,
                set_dates=_prefixed(row, "SET_DATES:"),
            )
        )
    return user_sets


def _import_user_problems(
    path: Path,
    courses: list[Course],
    users: list[User],
    sets: list[ProblemSet],
    problems: list[SetProblem],
) -> list[UserProblem]:
    course_ids = {course.course_name: course.course_id for course in courses}
    user_ids = {user.username: user.user_id for user in users}
    set_lookup = {(s.course_id, s.set_name): s.set_id for s in sets}
    problem_lookup = {
        (problem.course_id, problem.set_id, problem.problem_number): problem.set_problem_id
        for problem in problems
    }
    user_problems = []
    for row in _rows(path):
        course_id = course_ids.get(row["course_name"])
        user_id = user_ids.get(row["username"])
        set_id = set_lookup.get((course_id, row["set_name"]))
        problem_number = int(row["problem_number"])
        set_problem_id = problem_lookup.get((course_id, set_id, problem_number))
        if course_id is None or user_id is None or set_id is None or set_problem_id is None:
            continue
        user_problems.append(
            UserProblem(
                user_problem_id=len(user_problems) + 1,
                course_id=course_id,
                set_id=set_id,
                set_problem_id=set_problem_id,
                user_id=user_id,
                seed=int(row.get("seed") or 1234),
                status=float(row.get("status") or 0),
            )
        )
    return user_problems


def _rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _prefixed(row: dict[str, str], prefix: str) -> dict[str, Any]:
    values = {}
    for key, value in row.items():
        if key.startswith(prefix) and value not in {"", None}:
            bare_key = key.removeprefix(prefix)
            values[bare_key] = _scalar(value)
    return values


def _scalar(value: str) -> Any:
    if value in {"0", "1"}:
        return int(value)
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        return value


def _truthy(value: str | int | bool | None) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").lower() in {"1", "true", "yes", "y"}


def main() -> None:
    parser = argparse.ArgumentParser(description="Import WebWork3 CSV sample data")
    parser.add_argument("--source", type=Path, default=Path("t/db/sample_data"))
    parser.add_argument("--target", type=Path, default=Path("data"))
    args = parser.parse_args()
    import_sample_data(args.source, FileStore(args.target))


if __name__ == "__main__":
    main()
