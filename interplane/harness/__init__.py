"""The case harness: one role-checked verb set for researcher and model (see docs/CONTRACT.md)."""
from .contract import Harness, HarnessError, NotAvailable, ROLE_VERBS

__all__ = ['Harness', 'HarnessError', 'NotAvailable', 'ROLE_VERBS']
