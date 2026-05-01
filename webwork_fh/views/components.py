from __future__ import annotations

from typing import Any

from fasthtml.common import *  # noqa: F403

from webwork_fh.models import Course, ProblemSet, RenderResult, SetProblem, User, UserProblem


APP_CSS = Style(
    """
    :root { color-scheme: light; --ww-blue:#1f4f7a; --ww-line:#d7dee8; --ww-bg:#f6f8fb; }
    body { margin:0; font-family:system-ui,-apple-system,Segoe UI,sans-serif; background:var(--ww-bg); color:#17202a; }
    a { color:#174f83; text-decoration:none; }
    a:hover { text-decoration:underline; }
    .ww-shell { min-height:100vh; }
    .ww-topbar { display:flex; gap:1rem; align-items:center; justify-content:space-between;
      padding:.75rem 1rem; color:white; background:var(--ww-blue); }
    .ww-topbar a { color:white; }
    .ww-brand { font-weight:700; }
    .ww-nav { display:flex; gap:.75rem; flex-wrap:wrap; }
    .ww-main { width:min(1120px, calc(100% - 2rem)); margin:1rem auto 3rem; }
    .ww-panel { background:white; border:1px solid var(--ww-line); border-radius:8px; padding:1rem; margin:1rem 0; }
    .ww-error { border-color:#d33; background:#fff7f7; }
    .ww-grid { display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:1rem; }
    .ww-actions { display:flex; gap:.5rem; align-items:center; flex-wrap:wrap; }
    .ww-muted { color:#607080; }
    table { width:100%; border-collapse:collapse; background:white; }
    th, td { padding:.55rem .65rem; border-bottom:1px solid var(--ww-line); text-align:left; vertical-align:top; }
    th { background:#eef3f8; font-weight:650; }
    label { display:block; font-weight:600; margin:.6rem 0 .25rem; }
    input, select, textarea { width:100%; max-width:38rem; box-sizing:border-box; padding:.5rem; border:1px solid #bbc6d2; border-radius:6px; }
    button, .ww-button { display:inline-flex; align-items:center; justify-content:center; min-height:2.2rem;
      padding:.45rem .75rem; border-radius:6px; border:1px solid #1f4f7a; background:#1f4f7a; color:white; cursor:pointer; }
    .ww-secondary { background:white; color:#1f4f7a; }
    .ww-problem { background:white; border:1px solid var(--ww-line); border-radius:8px; overflow:hidden; }
    .ww-problem-toolbar { padding:.75rem; display:flex; justify-content:space-between; gap:.75rem; background:#eef3f8; }
    .ww-problem-body, .ww-answer-template { padding:1rem; }
    .ww-answer-template { border-bottom:1px solid var(--ww-line); background:#fbfcfe; }
    """
)


def page(title: str, *content: Any, user: User | None = None) -> Any:
    nav = [
        A("Courses", href="/courses"),
        A("Auth Profile", href="/auth/profile"),
        A("Logout", href="/auth/logout"),
    ]
    if user and user.is_admin:
        nav.insert(1, A("Admin", href="/admin"))
    return Html(
        Head(
            Title(title),
            Meta(name="viewport", content="width=device-width, initial-scale=1"),
            Script(src="https://unpkg.com/htmx.org@1.9.12"),
            Script(src="/renderer/mathjax/tex-chtml.js", id="MathJax-script"),
            APP_CSS,
        ),
        Body(
            Div(
                Div(
                    A("WeBWorK FastHTML", href="/courses", cls="ww-brand"),
                    Div(*nav, cls="ww-nav"),
                    cls="ww-topbar",
                ),
                Main(*content, cls="ww-main"),
                cls="ww-shell",
            )
        ),
    )


def panel(title: str, *content: Any) -> Any:
    return Section(H2(title), *content, cls="ww-panel")


def action_link(label: str, href: str, secondary: bool = False) -> Any:
    cls = "ww-button ww-secondary" if secondary else "ww-button"
    return A(label, href=href, cls=cls)


def course_cards(courses: list[Course]) -> Any:
    if not courses:
        return P("No courses are available for this account.", cls="ww-muted")
    return Div(
        *[
            Div(
                H3(course.course_name),
                P(f"Course ID: {course.course_id}", cls="ww-muted"),
                Div(
                    action_link("Student", f"/courses/{course.course_id}/student"),
                    action_link("Instructor", f"/courses/{course.course_id}/instructor", secondary=True),
                    cls="ww-actions",
                ),
                cls="ww-panel",
            )
            for course in courses
        ],
        cls="ww-grid",
    )


def set_table(course_id: int, sets: list[ProblemSet], role: str = "student") -> Any:
    rows = []
    for problem_set in sorted(sets, key=lambda s: s.set_name):
        if role == "student":
            href = f"/courses/{course_id}/student/sets/{problem_set.set_id}"
        else:
            href = f"/courses/{course_id}/instructor/sets/{problem_set.set_id}"
        rows.append(
            Tr(
                Td(A(problem_set.set_name, href=href)),
                Td(problem_set.set_type),
                Td("yes" if problem_set.set_visible else "no"),
            )
        )
    return Table(Thead(Tr(Th("Set"), Th("Type"), Th("Visible"))), Tbody(*rows))


def problem_table(course_id: int, set_id: int, problems: list[SetProblem], role: str) -> Any:
    rows = []
    for problem in problems:
        if role == "student":
            href = (
                f"/courses/{course_id}/student/sets/{set_id}/problems/{problem.set_problem_id}"
            )
        else:
            href = (
                f"/courses/{course_id}/instructor/sets/{set_id}/problems/{problem.set_problem_id}"
            )
        rows.append(Tr(Td(A(str(problem.problem_number), href=href)), Td(problem.file_path), Td(problem.weight)))
    return Table(Thead(Tr(Th("#"), Th("Problem file"), Th("Weight"))), Tbody(*rows))


def user_table(users: list[User]) -> Any:
    return Table(
        Thead(Tr(Th("Username"), Th("Name"), Th("Email"), Th("Admin"))),
        Tbody(
            *[
                Tr(
                    Td(user.username),
                    Td(user.display_name),
                    Td(user.email),
                    Td("yes" if user.is_admin else "no"),
                )
                for user in sorted(users, key=lambda u: u.username)
            ]
        ),
    )


def grade_table(items: list[tuple[SetProblem, UserProblem | None]]) -> Any:
    return Table(
        Thead(Tr(Th("#"), Th("File"), Th("Seed"), Th("Status"))),
        Tbody(
            *[
                Tr(
                    Td(str(problem.problem_number)),
                    Td(problem.file_path),
                    Td(str(user_problem.seed) if user_problem else ""),
                    Td(f"{user_problem.status:.2f}" if user_problem else "not assigned"),
                )
                for problem, user_problem in items
            ]
        ),
    )


def problem_view(
    *,
    result: RenderResult,
    action: str,
    problem: SetProblem,
    user_problem: UserProblem | None = None,
) -> Any:
    resource_tags = [
        Link(rel="stylesheet", href=src) for src in result.resources.get("css", [])
    ] + [Script(src=src) for src in result.resources.get("js", [])]
    status = f"{user_problem.status:.2f}" if user_problem else "preview"
    return Div(
        *resource_tags,
        Div(
            Div(
                Strong(f"Problem {problem.problem_number}"),
                Span(f"Status: {status}", cls="ww-muted"),
                cls="ww-problem-toolbar",
            ),
            Div(NotStr(result.answer_template), cls="ww-answer-template")
            if result.answer_template
            else "",
            Form(
                Div(NotStr(result.problem_text), cls="ww-problem-body"),
                Div(
                    *[
                        Button(button.value, name=button.name, value=button.value, type="submit")
                        for button in result.submit_buttons
                    ],
                    cls="ww-actions ww-problem-body",
                ),
                method="post",
                action=action,
                hx_post=action,
                hx_target="#problem-render",
                hx_swap="outerHTML",
            ),
            Div(*[P(error) for error in result.errors], cls="ww-panel ww-error") if result.errors else "",
            id="problem-render",
            cls="ww-problem",
        ),
    )

