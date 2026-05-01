from webwork_fh.models import RenderRequest
from webwork_fh.rendering import normalize_renderer_response, score_from_result


def test_render_request_serializes_booleans_and_answers():
    request = RenderRequest(
        sourceFilePath="Library/test.pg",
        problemSeed=123,
        showHints=True,
        showSolutions=False,
        submitted_answers={"AnSwEr0001": "42"},
    )

    fields = request.form_fields()

    assert fields["sourceFilePath"] == "Library/test.pg"
    assert fields["problemSeed"] == "123"
    assert fields["showHints"] == "1"
    assert fields["showSolutions"] == "0"
    assert fields["AnSwEr0001"] == "42"


def test_normalize_current_renderer_shape():
    result = normalize_renderer_response(
        {
            "renderedHTML": {
                "problemText": "<p>Problem</p>",
                "answerTemplate": "<input>",
                "submitButtons": [{"name": "submitAnswers", "value": "Check Answers"}],
                "scoreSummary": "1 / 2",
            },
            "flags": {"hintExists": 1},
            "resources": {"css": ["/a.css"], "js": ["/a.js"]},
        }
    )

    assert result.problem_text == "<p>Problem</p>"
    assert result.answer_template == "<input>"
    assert result.submit_buttons[0].name == "submitAnswers"
    assert result.resources["css"] == ["/a.css"]
    assert score_from_result(result) == 0.5

