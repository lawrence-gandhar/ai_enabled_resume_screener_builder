from app.modules.resume_builder.errors import message


def test_resume_and_shared_messages_are_both_found():
    assert message("nothing_read").startswith("No details could be read from this CV.")
    assert message("model_timeout") == "The AI gateway took too long to answer."
