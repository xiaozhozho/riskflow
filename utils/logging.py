import inspect
import os
import time
import logging
from logging import FileHandler, StreamHandler
from functools import wraps


def get_logger(name=None):
    """Create a package logger with file and console handlers.

    Args:
        name: Logger name. If None, detects the caller's module name automatically.
    """
    if name is None:
        try:
            caller_frame = inspect.stack()[1]
            caller_module = inspect.getmodule(caller_frame[0])
            name = caller_module.__name__ if caller_module else "riskflow"
        except (IndexError, AttributeError):
            name = "riskflow"

    log_dir = os.getenv("RISKFLOW_LOG_DIR", os.path.join(os.getcwd(), "log"))
    os.makedirs(log_dir, exist_ok=True)

    log_name = name.rsplit(".", 1)[-1]
    log_path = os.path.join(log_dir, f"{log_name}.log")

    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)

    if logger.handlers:
        return logger

    file_handler = FileHandler(log_path)
    console_handler = StreamHandler()

    file_handler.setLevel(logging.DEBUG)
    console_handler.setLevel(logging.INFO)

    formatter = logging.Formatter("%(asctime)s %(filename)s %(lineno)s %(message)s")
    file_handler.setFormatter(formatter)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger


def runtime(function):
    """Store a decorated instance method's runtime on the instance."""

    @wraps(function)
    def wrap(self, *args, **kwargs):
        start = time.time()
        result = function(self, *args, **kwargs)
        costime = round(time.time() - start, 2)
        self.__dict__[f"{function.__name__}_time"] = costime
        return result

    return wrap
