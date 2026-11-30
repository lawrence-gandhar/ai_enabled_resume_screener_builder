"""Initial data. Empty for now."""

from service_kit.seed import log_seeding, run_seeders

SEEDERS: list = []


def seed() -> int:
    return run_seeders(SEEDERS)


if __name__ == "__main__":
    log_seeding(seed())
