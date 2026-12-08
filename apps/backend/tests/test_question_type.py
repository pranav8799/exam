from app.utils.question_type import clean_question_type, resolve_question_type


def test_placeholders_mean_no_type():
    for value in (None, "", "  ", "Conceptual Reasoning", "conceptual reasoning ", "Extraction Stage Initialized", "None", "null"):
        assert clean_question_type(value) is None, value


def test_real_type_is_kept_and_trimmed():
    assert clean_question_type("  Statement Based ") == "Statement Based"


def test_authored_tag_wins_over_metadata():
    assert resolve_question_type({"question_type": "Match the Following"}, "Assertion Reason") == "Match the Following"


def test_placeholder_tag_falls_through_to_real_metadata():
    assert resolve_question_type({"question_type": "Conceptual Reasoning"}, "Assertion Reason") == "Assertion Reason"


def test_placeholder_everywhere_gives_no_type():
    assert resolve_question_type({"question_type": "Conceptual Reasoning"}, "Conceptual Reasoning") is None
    assert resolve_question_type(None, "Conceptual Reasoning") is None
    assert resolve_question_type("not-a-dict", None) is None
