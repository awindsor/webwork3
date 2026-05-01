from webwork_fh.models import SetProblem, UserProblem, UserSet, merge_user_problem


def test_merge_user_problem_applies_user_overrides():
    set_problem = SetProblem(
        set_problem_id=10,
        course_id=1,
        set_id=2,
        problem_number=3,
        problem_params={"file_path": "Library/a.pg", "weight": 1},
    )
    user_problem = UserProblem(
        user_problem_id=20,
        course_id=1,
        set_id=2,
        set_problem_id=10,
        user_id=7,
        seed=4321,
        status=0.5,
        problem_params={"weight": 2},
    )
    user_set = UserSet(user_set_id=1, course_id=1, set_id=2, user_id=7)

    merged = merge_user_problem(set_problem, user_problem, user_set)

    assert merged["seed"] == 4321
    assert merged["problem_params"]["file_path"] == "Library/a.pg"
    assert merged["problem_params"]["weight"] == 2

