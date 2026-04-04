"""Parse and validate ETL spec YAML files.

Models are defined in utils.models (single source of truth).
This module provides the file-based parsing entry point.
"""

from utils.models import ETLSpec, Source, Transformation, Target, DQCheck, DataQuality
from utils.spec_helpers import parse_spec_file

# Re-export for backwards compatibility
__all__ = ["ETLSpec", "Source", "Transformation", "Target", "DQCheck", "DataQuality", "parse_spec"]


def parse_spec(spec_path):
    """Parse a YAML ETL spec file and return a validated ETLSpec."""
    return parse_spec_file(spec_path)
