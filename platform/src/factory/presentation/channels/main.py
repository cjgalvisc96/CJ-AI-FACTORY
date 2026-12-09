import os

import uvicorn

from factory.core import logging as factory_logging
from factory.core.container import Container
from factory.core.settings import settings
from factory.presentation.channels.app import create_app


def main() -> None:
    factory_logging.configure(settings().log_level)
    app = create_app(Container(settings()).channels, os.environ.get("CHANNEL_SHARED_SECRET", ""))
    uvicorn.run(app, host="0.0.0.0", port=8080, log_config=None)
