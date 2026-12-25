"""Compatibility shim — canonical implementation moved to ``security.aead``.

Importing ``verifier`` still works unchanged (e.g. ``FrameVerifier``,
``configure``, ``verify_and_decrypt``, ``build_nonce``, ``build_aad``).
New code should import from ``security`` instead.
"""
from security.aead import *  # noqa: F401,F403
from security.aead import __all__  # re-export for star-imports
