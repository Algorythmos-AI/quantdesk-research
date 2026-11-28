"""Reports: JSON documents of numbers and codes, validated against report.schema.json before they are written."""

from quantdesk_research.reports.render import (
    ReportError,
    attribution_report,
    drift_report,
    dump,
    parity_report,
    schema,
    tca_report,
    validate,
    write_report,
)

__all__ = [
    "ReportError",
    "attribution_report",
    "drift_report",
    "dump",
    "parity_report",
    "schema",
    "tca_report",
    "validate",
    "write_report",
]
