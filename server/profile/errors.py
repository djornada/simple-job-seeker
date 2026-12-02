"""Errors shared by the profile importers (ZIP and PDF)."""


class ProfileError(ValueError):
    """The import couldn't produce a usable profile; the message says why."""
