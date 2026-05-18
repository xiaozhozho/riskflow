import os
import time
import logging
from logging import FileHandler, StreamHandler
from functools import wraps


def get_logger():
    """Create a package logger with file and console handlers."""
    log_dir = os.getenv("RISKFLOW_LOG_DIR", os.path.join(os.getcwd(), "log"))
    os.makedirs(log_dir, exist_ok=True)

    script_name = os.path.splitext(os.path.basename(__file__))[0]
    log_path = os.path.join(log_dir, f"{script_name}.log")

    logger = logging.getLogger(script_name)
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
