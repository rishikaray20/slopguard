import pytest

from slopguard.domain.contact import checked_contact


@pytest.mark.parametrize(
    "value",
    [
        "tests@example.invalid",
        " me+sg@lab.example.org ",
        "https://example.org/contact",
        "https://x.example:8443",
    ],
)
def test_addresses_and_https_urls_are_accepted(value: str) -> None:
    assert checked_contact(value) == value.strip()


@pytest.mark.parametrize(
    "value",
    [
        "x",
        "me@localhost",
        "http://example.org",
        "a@b.example; evil",
        "a@b.example)",
        "a@b.example\r\nX-Injected: 1",
        "https://example.org/a b",
        "javascript:alert(1)",
    ],
)
def test_anything_else_is_refused(value: str) -> None:
    with pytest.raises(ValueError, match="e-mail address or an https"):
        checked_contact(value)
