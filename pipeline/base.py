"""Base class for pipeline stages.

Every stage subclasses PipelineStage and overrides run(). The shared execute()
method times the stage, logs it and turns errors into a StageResult, so the
pipeline page can show the same facts for every stage (polymorphism).
"""
import logging
import time

from pipeline.errors import PipelineError, StageFailed

log = logging.getLogger("pipeline")


class StageResult:
    def __init__(self, name):
        self.name = name
        self.status = "pending"       # pending, done or failed
        self.records_in = 0
        self.records_out = 0
        self.rejected = 0
        self.seconds = 0.0
        self.message = ""

    def as_dict(self):
        return dict(self.__dict__)


class PipelineStage:
    name = "Stage"

    def __init__(self):
        self._logger = log            # protected: subclasses may use it
        self.__runs = 0               # private: only this class changes it

    @property
    def runs(self):
        return self.__runs

    def run(self, records, context):
        """Do the stage's work and return the records for the next stage."""
        raise NotImplementedError("Each stage must override run().")

    def describe(self, output):
        """One line for the stage result. Subclasses may override."""
        return f"{len(output)} record(s) passed on"

    def execute(self, records, context):
        result = StageResult(self.name)
        result.records_in = 0 if records is None else len(records)
        rejected_before = len(context["rejected"])
        started = time.perf_counter()
        output, failed = [], False
        try:
            output = self.run(records, context)
        except PipelineError as error:
            failed = True
            result.message = str(error)
        else:
            result.message = self.describe(output)
        finally:
            result.seconds = round(time.perf_counter() - started, 4)
            self.__runs += 1
        result.status = "failed" if failed else "done"
        result.records_out = len(output)
        result.rejected = len(context["rejected"]) - rejected_before
        self._logger.info("%s %s: in=%d out=%d rejected=%d (%s)", self.name, result.status,
                          result.records_in, result.records_out, result.rejected,
                          result.message)
        if failed:
            raise StageFailed(result)
        return output, result
