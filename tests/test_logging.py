"""Verify logging module behavior."""


def test_get_logger_returns_logger():
    """get_logger() should return a Logger instance."""
    from riskflow.utils.logging import get_logger

    logger = get_logger()
    import logging
    assert isinstance(logger, logging.Logger)


def test_get_logger_with_explicit_name():
    """get_logger('custom_name') should use that name."""
    from riskflow.utils.logging import get_logger

    logger = get_logger("riskflow.test.module")
    assert logger.name == "riskflow.test.module"


def test_get_logger_caller_detection():
    """get_logger() without args should detect caller module name."""
    from riskflow.utils.logging import get_logger

    logger = get_logger()
    # With caller detection, the logger name should not be "logging" (the old bug)
    assert logger.name != "logging", (
        "get_logger() should detect caller, not use __file__"
    )
