"""Sequential accounting source; runtime validation is deferred."""

from .sqlite import Ledger, LedgerError

__all__ = ["Ledger", "LedgerError"]
