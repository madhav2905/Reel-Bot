import logging
import sys

def setup_logging(level: str = "INFO") -> None:
    """
    Configure the root logger with a specified logging level and output format.

    Args:
        level (str): Logging level to use (DEBUG, INFO, WARNING, ERROR).
                     Defaults to "INFO".

    Returns:
        None
    """
    root = logging.getLogger()  # Fetches global root logger
    root.setLevel(level.upper())
    root.handlers.clear()   # Clears pre-existing output handlers to prevent duplicates on re-init

    # Create a stream handler to output logs to standard output
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
        )
    )
    root.addHandler(handler)

    # Silence noisy third-party loggers
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

def get_logger(name: str) -> logging.Logger:
    """
    Retrieve a lnamed logger instance.

    Args:
        name: Logger name (typically __name__ of the calling module).

    Returns:
        logging.Logger: Logger instance associated with the specified name.
    """
    return logging.getLogger(name)