"""Custom exceptions for the processing pipeline."""


class PipelineError(Exception):
    """Base class for every pipeline problem."""


class SourceNotFoundError(PipelineError):
    """The input file is missing or cannot be read."""


class SourceFormatError(PipelineError):
    """The input file is not a CSV or JSON list."""


class MissingFieldError(PipelineError):
    """A required field is empty."""


class InvalidValueError(PipelineError):
    """A field has a wrong type, format or out-of-range value."""


class DuplicateRecordError(PipelineError):
    """The same beneficiary appears twice."""


class StageFailed(PipelineError):
    """A whole stage could not run. Carries the stage result."""

    def __init__(self, result):
        super().__init__(f"{result.name} failed: {result.message}")
        self.result = result
