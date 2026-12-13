"""Expected application failures and their CLI exit codes."""


class SageDevError(Exception):
    exit_code = 1


class InvalidInput(SageDevError):
    exit_code = 2


class MissingProject(SageDevError):
    exit_code = 3


class Conflict(SageDevError):
    exit_code = 4


class StorageError(SageDevError):
    exit_code = 6
