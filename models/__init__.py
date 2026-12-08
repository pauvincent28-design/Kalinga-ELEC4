"""Shared pieces for the data layer."""


class ValidationError(Exception):
    """Submitted data broke a rule. `errors` maps a field name to a message.

    The key "form" is used for problems that belong to the whole form.
    """

    def __init__(self, errors):
        if not isinstance(errors, dict):
            errors = {"form": str(errors)}
        self.errors = errors
        super().__init__("; ".join(errors.values()))


class DuplicateClaimError(ValidationError):
    """The beneficiary already has a claim for this payout schedule."""


class Record:
    """Read-only wrapper that exposes database columns as attributes."""

    def __init__(self, row):
        self._data = dict(row)

    def __getattr__(self, name):
        data = self.__dict__.get("_data", {})
        try:
            return data[name]
        except KeyError:
            raise AttributeError(name) from None

    def field(self, name, default=None):
        """Read a column by name. (Not called get, which models use to load by id.)"""
        return self._data.get(name, default)
