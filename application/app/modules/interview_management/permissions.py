from enum import StrEnum


class Permission(StrEnum):
    MANAGE_DOCUMENTS = "manage_documents"
    MANAGE_QUESTIONS = "manage_questions"
    MANAGE_PARTICIPANTS = "manage_participants"
    TAKE_TESTS = "take_tests"  # the only one a participant has
