import runpy
import sys
from pathlib import Path
from unittest.mock import patch

if __name__ == "__main__":
    mocks = Path(__file__).resolve().parents[3] / "mocks"
    sys.path.insert(0, str(mocks))
    import payments
    from cas import Authority

    login = Authority.login

    def short_session(authority, data):
        return {**login(authority, data), "expires_in": 12}

    with (
        patch.object(Authority, "login", short_session),
        patch.object(payments, "lookup", return_value=payments.Evidence("inconclusive")),
    ):
        runpy.run_path(str(mocks / "main.py"), run_name="__main__")
