from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

from fasthtml.common import *  # noqa: F403
from starlette.responses import JSONResponse, RedirectResponse

from .auth import (
    current_domain_user,
    require_admin,
    require_course_role,
    require_domain_user,
    setup_fasthtml_auth,
    sync_auth_users,
)
from .importers import import_sample_data
from .models import Course, ProblemSet, RenderRequest, Role, SetProblem, User, UserProblem
from .rendering import PGRenderer, score_from_result
from .storage import FileStore
from .views.components import (
    action_link,
    course_cards,
    grade_table,
    page,
    panel,
    problem_table,
    problem_view,
    set_table,
    user_table,
)


INSTRUCTOR_ROLES = {Role.COURSE_ADMIN.value, Role.INSTRUCTOR.value}
COURSE_ROLES = {Role.COURSE_ADMIN.value, Role.INSTRUCTOR.value, Role.TA.value, Role.STUDENT.value}


def create_app(
    *,
    data_root: str | Path = "data",
    auth_db: str | Path | None = None,
    renderer_url: str | None = None,
    import_sample: bool = False,
):
    store = FileStore(data_root)
    store.initialize()
    if import_sample and not store.list_courses():
        import_sample_data(Path("t/db/sample_data"), store)

    settings = store.settings()
    renderer = PGRenderer(
        endpoint=renderer_url
        or os.getenv("WEBWORK_RENDERER_URL")
        or settings.get("renderer_url")
        or "http://localhost:3001/renderer/render-api"
    )
    auth_setup = setup_fasthtml_auth(Path(auth_db or Path(data_root) / "auth.db"))
    sync_auth_users(auth_setup.manager, store)

    hdrs = ()
    try:
        from monsterui.all import Theme

        hdrs = Theme.blue.headers()
    except Exception:
        hdrs = ()

    app = FastHTML(before=auth_setup.beforeware, hdrs=hdrs)

    try:
        auth_setup.manager.register_routes(app, include_admin=True)
    except TypeError:
        auth_setup.manager.register_routes(app)

    @app.route("/health")
    def health():
        return JSONResponse({"ok": True})

    @app.route("/")
    def index():
        return RedirectResponse("/courses", status_code=303)

    @app.route("/about")
    def about(req):
        user = current_domain_user(req, store)
        return page(
            "About",
            panel(
                "Python/FastHTML WeBWorK",
                P("This side-by-side Python port uses FastHTML, HTMX, file-backed data, and the existing PG renderer."),
                P("Authentication is provided by fasthtml-auth; course roles are resolved from WebWork data files."),
            ),
            user=user,
        )

    @app.route("/courses")
    @require_domain_user(store)
    def courses(req):
        user = current_domain_user(req, store)
        assert user is not None
        visible_courses = store.list_courses() if user.is_admin else store.courses_for_user(user.user_id)
        return page("Courses", H1("Courses"), course_cards(visible_courses), user=user)

    @app.route("/courses/{course_id}/student")
    @require_course_role(store, COURSE_ROLES)
    def student_dashboard(req, course_id: int):
        user = current_domain_user(req, store)
        course = _course_or_404(store, course_id)
        sets = [s for s in store.sets_for_course(course_id) if s.set_visible]
        return page(
            f"{course.course_name} Student",
            H1(course.course_name),
            panel("Available Sets", set_table(course_id, sets, role="student")),
            panel("Grades", _student_grade_summary(store, course_id, user.user_id if user else 0)),
            user=user,
        )

    @app.route("/courses/{course_id}/student/sets/{set_id}")
    @require_course_role(store, COURSE_ROLES)
    def student_set(req, course_id: int, set_id: int):
        user = current_domain_user(req, store)
        course = _course_or_404(store, course_id)
        problem_set = _set_or_404(store, set_id)
        problems = store.problems_for_set(set_id)
        return page(
            problem_set.set_name,
            H1(f"{course.course_name}: {problem_set.set_name}"),
            panel("Problems", problem_table(course_id, set_id, problems, role="student")),
            user=user,
        )

    @app.route("/courses/{course_id}/student/sets/{set_id}/problems/{set_problem_id}")
    @require_course_role(store, COURSE_ROLES)
    async def student_problem(req, course_id: int, set_id: int, set_problem_id: int):
        user = current_domain_user(req, store)
        assert user is not None
        problem = _problem_or_404(store, set_problem_id)
        user_problem = _ensure_user_problem(store, problem, user.user_id)
        result = await renderer.render(_render_request(problem, user_problem, instructor=False))
        return page(
            f"Problem {problem.problem_number}",
            H1(f"Problem {problem.problem_number}"),
            problem_view(
                result=result,
                action=f"/courses/{course_id}/student/sets/{set_id}/problems/{set_problem_id}/submit",
                problem=problem,
                user_problem=user_problem,
            ),
            user=user,
        )

    @app.route("/courses/{course_id}/student/sets/{set_id}/problems/{set_problem_id}/submit", methods=["POST"])
    @require_course_role(store, COURSE_ROLES)
    async def submit_problem(req, course_id: int, set_id: int, set_problem_id: int):
        user = current_domain_user(req, store)
        assert user is not None
        problem = _problem_or_404(store, set_problem_id)
        user_problem = _ensure_user_problem(store, problem, user.user_id)
        form = dict(await req.form())
        request = _render_request(problem, user_problem, instructor=False, submitted_answers=form)
        result = await renderer.render(request)
        status_after = score_from_result(result, default=user_problem.status)
        store.record_attempt(
            user_problem=user_problem,
            status_after=status_after,
            answers=form,
            renderer_flags=result.flags,
        )
        updated_problem = store.find_user_problem(user_problem.user_problem_id) or user_problem
        return problem_view(
            result=result,
            action=f"/courses/{course_id}/student/sets/{set_id}/problems/{set_problem_id}/submit",
            problem=problem,
            user_problem=updated_problem,
        )

    @app.route("/courses/{course_id}/instructor")
    @require_course_role(store, INSTRUCTOR_ROLES)
    def instructor_dashboard(req, course_id: int):
        user = current_domain_user(req, store)
        course = _course_or_404(store, course_id)
        return page(
            f"{course.course_name} Instructor",
            H1(course.course_name),
            Div(
                action_link("Classlist", f"/courses/{course_id}/instructor/classlist"),
                action_link("Sets", f"/courses/{course_id}/instructor/sets"),
                action_link("Problem Preview", f"/courses/{course_id}/instructor/preview"),
                action_link("Statistics", f"/courses/{course_id}/instructor/statistics"),
                cls="ww-actions",
            ),
            user=user,
        )

    @app.route("/courses/{course_id}/instructor/classlist")
    @require_course_role(store, INSTRUCTOR_ROLES)
    def classlist(req, course_id: int):
        user = current_domain_user(req, store)
        member_ids = {m.user_id for m in store.list_memberships() if m.course_id == course_id}
        users = [u for u in store.list_users() if u.user_id in member_ids]
        return page(
            "Classlist",
            H1("Classlist"),
            user_table(users),
            panel(
                "Add User",
                Form(
                    Label("Username"),
                    Input(name="username", required=True),
                    Label("First name"),
                    Input(name="first_name"),
                    Label("Last name"),
                    Input(name="last_name"),
                    Label("Email"),
                    Input(name="email"),
                    Label("Role"),
                    Select(
                        *[Option(role.value, value=role.value) for role in Role],
                        name="role",
                    ),
                    Button("Add user", type="submit"),
                    method="post",
                    action=f"/courses/{course_id}/instructor/classlist",
                ),
            ),
            user=user,
        )

    @app.route("/courses/{course_id}/instructor/classlist", methods=["POST"])
    @require_course_role(store, INSTRUCTOR_ROLES)
    async def add_classlist_user(req, course_id: int):
        form = dict(await req.form())
        existing = store.find_user_by_username(str(form.get("username", "")))
        if existing:
            new_user = existing
        else:
            new_user = store.upsert_user(
                User(
                    user_id=0,
                    username=str(form.get("username", "")),
                    first_name=str(form.get("first_name", "")),
                    last_name=str(form.get("last_name", "")),
                    email=str(form.get("email", "")),
                )
            )
        memberships = store.list_memberships()
        if not store.find_membership(course_id, new_user.user_id):
            from .models import Membership

            memberships.append(
                Membership(
                    membership_id=store.next_id(memberships, "membership_id"),
                    course_id=course_id,
                    user_id=new_user.user_id,
                    role=str(form.get("role") or Role.STUDENT.value),
                )
            )
            store.save_memberships(memberships)
        return RedirectResponse(f"/courses/{course_id}/instructor/classlist", status_code=303)

    @app.route("/courses/{course_id}/instructor/sets")
    @require_course_role(store, INSTRUCTOR_ROLES)
    def instructor_sets(req, course_id: int):
        user = current_domain_user(req, store)
        return page(
            "Sets",
            H1("Problem Sets"),
            set_table(course_id, store.sets_for_course(course_id), role="instructor"),
            panel(
                "Create Set",
                Form(
                    Label("Set name"),
                    Input(name="set_name", required=True),
                    Label("Type"),
                    Select(
                        Option("Homework", value="HW"),
                        Option("Quiz", value="QUIZ"),
                        Option("Review", value="REVIEW"),
                        name="set_type",
                    ),
                    Button("Create set", type="submit"),
                    method="post",
                    action=f"/courses/{course_id}/instructor/sets",
                ),
            ),
            user=user,
        )

    @app.route("/courses/{course_id}/instructor/sets", methods=["POST"])
    @require_course_role(store, INSTRUCTOR_ROLES)
    async def create_set(req, course_id: int):
        form = dict(await req.form())
        store.upsert_set(
            ProblemSet(
                set_id=0,
                course_id=course_id,
                set_name=str(form.get("set_name", "")),
                set_type=str(form.get("set_type", "HW")),
                set_visible=True,
            )
        )
        return RedirectResponse(f"/courses/{course_id}/instructor/sets", status_code=303)

    @app.route("/courses/{course_id}/instructor/sets/{set_id}")
    @require_course_role(store, INSTRUCTOR_ROLES)
    def instructor_set(req, course_id: int, set_id: int):
        user = current_domain_user(req, store)
        problem_set = _set_or_404(store, set_id)
        problems = store.problems_for_set(set_id)
        return page(
            problem_set.set_name,
            H1(problem_set.set_name),
            problem_table(course_id, set_id, problems, role="instructor"),
            panel(
                "Add Problem",
                Form(
                    Label("Problem number"),
                    Input(name="problem_number", type="number", min="1", required=True),
                    Label("File path"),
                    Input(name="file_path", placeholder="Library/.../problem.pg"),
                    Label("Weight"),
                    Input(name="weight", type="number", step="0.1", value="1"),
                    Button("Add problem", type="submit"),
                    method="post",
                    action=f"/courses/{course_id}/instructor/sets/{set_id}/problems",
                ),
            ),
            user=user,
        )

    @app.route("/courses/{course_id}/instructor/sets/{set_id}/problems", methods=["POST"])
    @require_course_role(store, INSTRUCTOR_ROLES)
    async def add_problem(req, course_id: int, set_id: int):
        form = dict(await req.form())
        store.upsert_problem(
            SetProblem(
                set_problem_id=0,
                course_id=course_id,
                set_id=set_id,
                problem_number=int(form.get("problem_number") or 1),
                problem_params={
                    "file_path": str(form.get("file_path", "")),
                    "weight": float(form.get("weight") or 1),
                },
            )
        )
        return RedirectResponse(f"/courses/{course_id}/instructor/sets/{set_id}", status_code=303)

    @app.route("/courses/{course_id}/instructor/sets/{set_id}/problems/{set_problem_id}")
    @require_course_role(store, INSTRUCTOR_ROLES)
    async def instructor_problem(req, course_id: int, set_id: int, set_problem_id: int):
        user = current_domain_user(req, store)
        problem = _problem_or_404(store, set_problem_id)
        result = await renderer.render(_render_request(problem, None, instructor=True))
        return page(
            f"Preview Problem {problem.problem_number}",
            H1(f"Preview Problem {problem.problem_number}"),
            problem_view(
                result=result,
                action=f"/courses/{course_id}/instructor/sets/{set_id}/problems/{set_problem_id}/preview",
                problem=problem,
            ),
            user=user,
        )

    @app.route("/courses/{course_id}/instructor/sets/{set_id}/problems/{set_problem_id}/preview", methods=["POST"])
    @require_course_role(store, INSTRUCTOR_ROLES)
    async def instructor_problem_submit(req, course_id: int, set_id: int, set_problem_id: int):
        problem = _problem_or_404(store, set_problem_id)
        form = dict(await req.form())
        result = await renderer.render(_render_request(problem, None, instructor=True, submitted_answers=form))
        return problem_view(
            result=result,
            action=f"/courses/{course_id}/instructor/sets/{set_id}/problems/{set_problem_id}/preview",
            problem=problem,
        )

    @app.route("/courses/{course_id}/instructor/preview")
    @require_course_role(store, INSTRUCTOR_ROLES)
    def problem_preview_form(req, course_id: int):
        user = current_domain_user(req, store)
        return page(
            "Problem Preview",
            H1("Problem Preview"),
            panel(
                "Render By Path",
                Form(
                    Label("PG file path"),
                    Input(name="file_path", placeholder="Library/.../problem.pg", required=True),
                    Label("Seed"),
                    Input(name="seed", value="1234", type="number"),
                    Button("Preview", type="submit"),
                    method="post",
                    action=f"/courses/{course_id}/instructor/preview",
                    hx_post=f"/courses/{course_id}/instructor/preview",
                    hx_target="#preview-result",
                ),
            ),
            Div(id="preview-result"),
            user=user,
        )

    @app.route("/courses/{course_id}/instructor/preview", methods=["POST"])
    @require_course_role(store, INSTRUCTOR_ROLES)
    async def problem_preview(req, course_id: int):
        form = dict(await req.form())
        problem = SetProblem(
            set_problem_id=0,
            course_id=course_id,
            set_id=0,
            problem_number=0,
            problem_params={"file_path": str(form.get("file_path", "")), "weight": 1},
        )
        fake_user_problem = UserProblem(
            user_problem_id=0,
            course_id=course_id,
            set_id=0,
            set_problem_id=0,
            user_id=0,
            seed=int(form.get("seed") or 1234),
        )
        result = await renderer.render(_render_request(problem, fake_user_problem, instructor=True))
        return Div(problem_view(result=result, action=f"/courses/{course_id}/instructor/preview", problem=problem), id="preview-result")

    @app.route("/courses/{course_id}/instructor/statistics")
    @require_course_role(store, INSTRUCTOR_ROLES)
    def statistics(req, course_id: int):
        user = current_domain_user(req, store)
        attempts = [a for a in store.list_attempts() if a.course_id == course_id]
        user_problems = [p for p in store.list_user_problems() if p.course_id == course_id]
        average = sum(p.status for p in user_problems) / len(user_problems) if user_problems else 0
        return page(
            "Statistics",
            H1("Statistics"),
            panel("Summary", P(f"Attempts: {len(attempts)}"), P(f"Average problem status: {average:.2f}")),
            user=user,
        )

    @app.route("/admin")
    @require_admin(store)
    def admin(req):
        user = current_domain_user(req, store)
        return page(
            "Admin",
            H1("Admin"),
            Div(action_link("Courses", "/admin/courses"), action_link("Users", "/admin/users"), cls="ww-actions"),
            user=user,
        )

    @app.route("/admin/courses")
    @require_admin(store)
    def admin_courses(req):
        user = current_domain_user(req, store)
        return page(
            "Admin Courses",
            H1("Courses"),
            Table(
                Thead(Tr(Th("ID"), Th("Name"), Th("Visible"))),
                Tbody(
                    *[
                        Tr(Td(str(c.course_id)), Td(c.course_name), Td("yes" if c.visible else "no"))
                        for c in store.list_courses()
                    ]
                ),
            ),
            panel(
                "Create Course",
                Form(
                    Label("Course name"),
                    Input(name="course_name", required=True),
                    Button("Create course", type="submit"),
                    method="post",
                    action="/admin/courses",
                ),
            ),
            user=user,
        )

    @app.route("/admin/courses", methods=["POST"])
    @require_admin(store)
    async def admin_create_course(req):
        form = dict(await req.form())
        store.upsert_course(Course(course_id=0, course_name=str(form.get("course_name", ""))))
        return RedirectResponse("/admin/courses", status_code=303)

    @app.route("/admin/users")
    @require_admin(store)
    def admin_users(req):
        user = current_domain_user(req, store)
        return page("Admin Users", H1("Users"), user_table(store.list_users()), user=user)

    return app


def _course_or_404(store: FileStore, course_id: int) -> Course:
    course = store.find_course(course_id)
    if course is None:
        raise KeyError(f"No course with id {course_id}")
    return course


def _set_or_404(store: FileStore, set_id: int) -> ProblemSet:
    problem_set = store.find_set(set_id)
    if problem_set is None:
        raise KeyError(f"No set with id {set_id}")
    return problem_set


def _problem_or_404(store: FileStore, set_problem_id: int) -> SetProblem:
    problem = store.find_problem(set_problem_id)
    if problem is None:
        raise KeyError(f"No problem with id {set_problem_id}")
    return problem


def _ensure_user_problem(store: FileStore, problem: SetProblem, user_id: int) -> UserProblem:
    existing = next(
        (
            up
            for up in store.list_user_problems()
            if up.set_problem_id == problem.set_problem_id and up.user_id == user_id
        ),
        None,
    )
    if existing:
        return existing
    user_problems = store.list_user_problems()
    user_problem = UserProblem(
        user_problem_id=store.next_id(user_problems, "user_problem_id"),
        course_id=problem.course_id,
        set_id=problem.set_id,
        set_problem_id=problem.set_problem_id,
        user_id=user_id,
        seed=1234 + user_id + problem.problem_number,
    )
    store.save_user_problems(user_problems + [user_problem])
    return user_problem


def _render_request(
    problem: SetProblem,
    user_problem: UserProblem | None,
    *,
    instructor: bool,
    submitted_answers: dict[str, Any] | None = None,
) -> RenderRequest:
    seed = user_problem.seed if user_problem else 1234
    return RenderRequest(
        sourceFilePath=problem.file_path,
        problemSeed=seed,
        permissionLevel=10 if instructor else 0,
        answerPrefix=f"{'INST' if instructor else 'USER'}{problem.problem_number}_",
        showHints=True,
        showSolutions=instructor,
        showPreviewButton=True,
        showCheckAnswersButton=True,
        showCorrectAnswersButton=instructor,
        submitted_answers=submitted_answers or {},
    )


def _student_grade_summary(store: FileStore, course_id: int, user_id: int):
    items = []
    for problem_set in store.sets_for_course(course_id):
        for problem in store.problems_for_set(problem_set.set_id):
            user_problem = next(
                (
                    up
                    for up in store.list_user_problems()
                    if up.user_id == user_id and up.set_problem_id == problem.set_problem_id
                ),
                None,
            )
            items.append((problem, user_problem))
    return grade_table(items)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the FastHTML WeBWorK port")
    parser.add_argument("--data", default=os.getenv("WEBWORK_DATA", "data"))
    parser.add_argument("--auth-db", default=os.getenv("WEBWORK_AUTH_DB"))
    parser.add_argument("--renderer-url", default=os.getenv("WEBWORK_RENDERER_URL"))
    parser.add_argument("--import-sample", action="store_true")
    parser.add_argument("--host", default=os.getenv("WEBWORK_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("WEBWORK_PORT", "8000")))
    args = parser.parse_args()

    app = create_app(
        data_root=args.data,
        auth_db=args.auth_db,
        renderer_url=args.renderer_url,
        import_sample=args.import_sample,
    )
    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
