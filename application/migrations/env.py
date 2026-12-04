from service_kit.audit import models as audit_models  # noqa: F401  registers tables
from service_kit.db import Base
from service_kit.migrations import run_migrations

from app.modules.academy import models as academy_models  # noqa: F401
from app.modules.data_management.connections import models as connection_models  # noqa: F401
from app.modules.interview_management import models as interview_models  # noqa: F401
from app.modules.resume_builder import models as resume_models  # noqa: F401
from app.modules.settings import models as settings_models  # noqa: F401
from app.modules.staff_learning import models as staff_models  # noqa: F401

run_migrations(Base.metadata)
