import json
import logging
import sys

import pytest

from factory.core.logging import JsonFormatter, configure

NOISY = ("botocore", "boto3", "urllib3", "httpx", "httpcore")


def make_record(message="hello %s", args=("world",), level=logging.INFO, exc_info=None):
    return logging.LogRecord("factory.test", level, __file__, 10, message, args, exc_info)


@pytest.fixture
def restore_logging():
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    levels = {name: logging.getLogger(name).level for name in NOISY}
    yield
    root.handlers[:] = handlers
    root.setLevel(level)
    for name, previous in levels.items():
        logging.getLogger(name).setLevel(previous)


def test_a_record_becomes_one_json_line():
    record = make_record()
    record.created = 0.0

    line = JsonFormatter().format(record)

    assert "\n" not in line
    assert json.loads(line) == {
        "time": "1970-01-01T00:00:00+00:00",
        "level": "INFO",
        "logger": "factory.test",
        "message": "hello world",
    }


def test_context_fields_are_merged_into_the_line():
    record = make_record()
    record.context = {"useCaseId": "uc-1", "stage": object}

    entry = json.loads(JsonFormatter().format(record))

    assert entry["useCaseId"] == "uc-1"
    assert entry["stage"] == "<class 'object'>"


def test_exceptions_are_included_as_text():
    try:
        raise ValueError("boom")
    except ValueError:
        record = make_record(level=logging.ERROR, exc_info=sys.exc_info())

    entry = json.loads(JsonFormatter().format(record))

    assert entry["level"] == "ERROR"
    assert "ValueError: boom" in entry["exception"]
    assert "Traceback" in entry["exception"]


def test_configure_logs_json_to_stdout_and_quietens_sdk_loggers(restore_logging, capsys):
    configure("DEBUG")

    root = logging.getLogger()
    assert root.level == logging.DEBUG
    (handler,) = root.handlers
    assert isinstance(handler.formatter, JsonFormatter)
    assert all(logging.getLogger(name).level == logging.WARNING for name in NOISY)

    handler.setStream(sys.stdout)
    logging.getLogger("factory.test").debug("configured", extra={"context": {"k": 1}})

    entry = json.loads(capsys.readouterr().out)
    assert (entry["message"], entry["level"], entry["k"]) == ("configured", "DEBUG", 1)


def test_configure_defaults_to_info_and_replaces_earlier_handlers(restore_logging):
    configure()
    configure()

    root = logging.getLogger()
    assert root.level == logging.INFO
    assert len(root.handlers) == 1
