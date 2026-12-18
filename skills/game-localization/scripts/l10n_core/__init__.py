"""Core of the game-localization skill. Python 3.10+, standard library only."""


class L10nError(Exception):
    """A problem the user has to fix before the command can run (exit code 2)."""
