"""Initialize or reset the local owner from a private interactive terminal."""

import getpass
import sys
import warnings

from previews.__main__ import LOCAL
from .security import Security, check_password


def main():
    if not sys.stdin.isatty():
        raise SystemExit("Run this command directly in an interactive terminal.")
    warnings.simplefilter("error", getpass.GetPassWarning)
    value = getpass.getpass("Choose a CloudPilot owner passphrase (15-128 characters): ")
    try:
        check_password(value)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    if getpass.getpass("Confirm passphrase: ") != value:
        raise SystemExit("Passphrases did not match.")
    Security(LOCAL).owner(value)
    print("Sign in as owner at http://127.0.0.1:8788/")


if __name__ == "__main__":
    main()
