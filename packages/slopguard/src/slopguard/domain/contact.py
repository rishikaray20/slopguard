"""The contact address that goes into every User-Agent (section 2 rule 5)."""

import re

_EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_URL = re.compile(
    r"https://[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?::[0-9]{1,5})?(?:/[A-Za-z0-9._~/%-]*)?"
)
INVALID_CONTACT = (
    "SLOPGUARD_CONTACT must be an e-mail address or an https:// URL a registry operator can "
    "reach you at"
)


def checked_contact(value: str) -> str:
    """Return ``value`` stripped, or raise ValueError unless it is an e-mail or https URL.

    The value is put into a header, so anything else (spaces, ``;``, parentheses, control
    characters, a stray token) is refused rather than sent.
    """
    stripped = value.strip()
    if _EMAIL.fullmatch(stripped) or _URL.fullmatch(stripped):
        return stripped
    raise ValueError(INVALID_CONTACT)
