"""Compatibility shim — canonical tests moved to ``security.test_helpers``.

Run either way:
    python -m unittest test_verifier          # legacy path
    python -m unittest security.test_helpers  # canonical path
"""
from security.test_helpers import *  # noqa: F401,F403
from security.test_helpers import (
    PSK, encrypt_frame, vitals_payload, VerifierTests,
)
