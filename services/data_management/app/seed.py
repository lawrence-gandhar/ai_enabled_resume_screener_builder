"""Initial data. Empty for now; every future entry must be safe to apply repeatedly."""

import logging

from app.logs import configure_logging

SEEDERS: list = []


def seed() -> int:
    for seeder in SEEDERS:
        seeder()
    return len(SEEDERS)


if __name__ == "__main__":
    configure_logging()
    logging.getLogger("app.seed").info("Seeding finished", extra={"context": {"seeders": seed()}})
