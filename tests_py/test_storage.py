from webwork_fh.models import Course, SetProblem, User, UserProblem
from webwork_fh.storage import FileStore


def test_file_store_round_trips_yaml_and_jsonl(tmp_path):
    store = FileStore(tmp_path)
    store.initialize()

    course = store.upsert_course(Course(course_id=0, course_name="Precalculus"))
    user = store.upsert_user(User(user_id=0, username="lisa"))
    problem = store.upsert_problem(
        SetProblem(
            set_problem_id=0,
            course_id=course.course_id,
            set_id=1,
            problem_number=1,
            problem_params={"file_path": "Library/test.pg", "weight": 1},
        )
    )
    user_problem = UserProblem(
        user_problem_id=1,
        course_id=course.course_id,
        set_id=1,
        set_problem_id=problem.set_problem_id,
        user_id=user.user_id,
        seed=1234,
    )
    store.save_user_problems([user_problem])

    attempt = store.record_attempt(
        user_problem=user_problem,
        status_after=1.0,
        answers={"AnSwEr0001": "42"},
        renderer_flags={"score": 1},
    )

    assert store.find_course(course.course_id).course_name == "Precalculus"
    assert store.find_user_by_username("lisa").user_id == user.user_id
    assert store.find_user_problem(1).status == 1.0
    assert store.list_attempts()[0].attempt_id == attempt.attempt_id

