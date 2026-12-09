"""One-shot job: create the metrics schema and the tenant row. Safe to run on every deploy."""

import logging

from factory.core import logging as factory_logging
from factory.core.container import Container
from factory.core.settings import settings


def main() -> None:
    factory_logging.configure(settings().log_level)
    Container(settings()).metrics.migrate(settings().tenant)
    logging.getLogger(__name__).info("metrics schema is up to date")
