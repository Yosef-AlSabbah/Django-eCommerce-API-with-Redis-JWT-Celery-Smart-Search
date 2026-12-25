import pytest


@pytest.fixture(autouse=True)
def no_requests_to_other_services(monkeypatch):
    """Fail a test that would call a real service. Such calls must be patched."""

    def refuse(self, method, url, **kwargs):
        raise AssertionError(f'A test tried to call {method} {url}')

    monkeypatch.setattr('requests.sessions.Session.request', refuse)
