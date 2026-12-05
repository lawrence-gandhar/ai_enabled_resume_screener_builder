"""The staff pages of the Academy: learning, catalog, created courses and resources."""

from dataclasses import dataclass

PATH = "/academy"


@dataclass(frozen=True)
class Shelf:
    """What one Academy page says while it has nothing to show."""

    address: str
    title: str
    subtitle: str
    empty: str
    icon: str


MY_LEARNING = Shelf(PATH, "My Learning", "Courses you have enrolled in.", "You have not enrolled in any course yet.",
                    "la-book-reader")
CATALOG = Shelf(f"{PATH}/catalog", "Course Catalog", "Courses created by other staff.", "No courses are published yet.",
                "la-th-list")
CREATED = Shelf(f"{PATH}/created", "Create Course", "Courses you have created.",
                "You have not created any course yet.", "la-chalkboard-teacher")
RESOURCES = Shelf(f"{PATH}/resources", "Resources", "Files and links you share for others to read.",
                  "You have not added any resource yet.", "la-folder-open")
REVIEWS = Shelf(f"{PATH}/reviews", "Reviews", "Courses assigned to you for review.",
                "No course is waiting for your review.", "la-clipboard-check")
MENU = tuple((shelf.title, shelf.address, shelf.icon)
             for shelf in (MY_LEARNING, CATALOG, CREATED, RESOURCES, REVIEWS))
