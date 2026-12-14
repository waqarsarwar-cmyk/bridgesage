"""Expected application failures and their CLI exit codes."""


class BridgeSageError(Exception):
    exit_code = 1


class InvalidInput(BridgeSageError):
    exit_code = 2


class MissingProject(BridgeSageError):
    exit_code = 3


class Conflict(BridgeSageError):
    exit_code = 4


class StorageError(BridgeSageError):
    exit_code = 6
