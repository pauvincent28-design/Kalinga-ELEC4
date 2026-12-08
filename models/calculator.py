"""Pension arithmetic in one place, so every page and the pipeline agree."""


class PensionCalculator:
    """Works out payout amounts in whole centavos.

    The monthly rate and months are kept in protected attributes (one underscore).
    The input check is a private method (two underscores).
    """

    CENTAVOS_PER_PESO = 10 ** 2          # exponent operator

    def __init__(self, monthly_rate_centavos, months=3):
        self._monthly = monthly_rate_centavos
        self._months = months
        self.__check_inputs()

    def __check_inputs(self):
        if not isinstance(self._monthly, int) or self._monthly <= 0:
            raise ValueError("The monthly pension must be a positive whole number of centavos.")
        if not isinstance(self._months, int) or not 1 <= self._months <= 12:
            raise ValueError("Months covered must be between 1 and 12.")

    @property
    def monthly_rate_centavos(self):
        return self._monthly

    def payout_total(self):
        """Amount for one payout period: monthly rate times months covered."""
        return self._monthly * self._months

    def total_with_arrears(self, missed_payouts):
        """Amount to hand over when earlier payouts of the same size were not claimed."""
        return self.payout_total() + missed_payouts * self.payout_total()

    def yearly_total(self):
        return self._monthly * 12

    @staticmethod
    def quarter_of(month):
        """Quarter number (1 to 4) of a calendar month, using floor division."""
        return (month - 1) // 3 + 1

    @staticmethod
    def months_until_next_quarter(month):
        """Months left before the next quarter starts, using the remainder operator."""
        return (3 - month % 3) % 3

    @staticmethod
    def average_per_person(budget_centavos, people):
        """Budget share per person. Returns None when there is nobody to pay."""
        return budget_centavos / people if people else None     # true division

    def pesos(self, centavos):
        return centavos / self.CENTAVOS_PER_PESO
