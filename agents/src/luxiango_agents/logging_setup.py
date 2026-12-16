"""Console diagnostics for app workflows; never enable credential-bearing HTTP URL logs."""
import logging


def configure_logging():
    logger = logging.getLogger("luxiango")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
