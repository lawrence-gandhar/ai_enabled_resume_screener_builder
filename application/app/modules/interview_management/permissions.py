from enum import StrEnum


class Permission(StrEnum):
    MANAGE_DOCUMENTS = "manage_documents"
    MANAGE_QUESTIONS = "manage_questions"
    MANAGE_PARTICIPANTS = "manage_participants"
