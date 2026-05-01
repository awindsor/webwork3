from pathlib import Path

from webwork_fh.importers import import_sample_data
from webwork_fh.storage import FileStore


def test_import_sample_data_from_existing_fixtures(tmp_path):
    source = Path("t/db/sample_data")
    store = FileStore(tmp_path)

    import_sample_data(source, store)

    assert store.find_user_by_username("lisa") is not None
    assert any(course.course_name == "Precalculus" for course in store.list_courses())
    assert store.list_sets()
    assert store.list_problems()
    assert store.list_user_problems()

