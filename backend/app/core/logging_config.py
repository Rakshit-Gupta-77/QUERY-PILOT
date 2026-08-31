"""Structured logging setup (spec: production structured logging).

structlog works with zero configuration (it ships sane defaults), which is
exactly the problem for production: those defaults favor human-readable
console output, not the machine-parseable JSON most log aggregators
(CloudWatch, Datadog, an ELK stack) expect. This module is the one place
that decides which renderer wins, based on environment — call
configure_logging() once, at process startup, before any logger is used."""

import logging
import sys

import structlog

from app.core.config import settings


def configure_logging() -> None:
    shared_processors: list = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
    ]

    if settings.is_production:
        processors = shared_processors + [
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ]
    else:
        processors = shared_processors + [structlog.dev.ConsoleRenderer()]

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=True,
    )
