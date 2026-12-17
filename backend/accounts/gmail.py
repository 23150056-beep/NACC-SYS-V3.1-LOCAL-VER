"""What counts as the same Gmail inbox.

Sign-up is Gmail only (design note 2026-12-16-gmail-code-sign-in-design.md),
and Gmail delivers `j.doe@gmail.com`, `jdoe@gmail.com`, `jdoe+anything@gmail.com`
and `jdoe@googlemail.com` to ONE mailbox. An account is therefore keyed by the
normalised form, not by what was typed: otherwise one person holds as many
accounts as they can think of spellings, and an archived address walks back in
by adding a dot.

The address an account stores is still the one typed (lowercased), because it is
what mail is sent to and what people recognise. `email_key` is what uniqueness
and lookups use.
"""
import re

DOMAINS = ("gmail.com", "googlemail.com")
CANONICAL_DOMAIN = "gmail.com"

# Gmail's own rule for what is left once dots and a +tag are dropped.
_LOCAL = re.compile(r"[a-z0-9]{6,30}")

NOT_GMAIL = "Use a Gmail address (name@gmail.com)."


def normalise(raw):
    """The one form of a Gmail address, or None when it is not one.

    Anything that is not text, has no single @, uses another domain or has a
    local part Gmail would not issue is None.
    """
    if not isinstance(raw, str):
        return None
    text = raw.strip().lower()
    local, at, domain = text.partition("@")
    if not at or "@" in domain or domain not in DOMAINS:
        return None
    local = local.split("+", 1)[0].replace(".", "")
    if not _LOCAL.fullmatch(local):
        return None
    return f"{local}@{CANONICAL_DOMAIN}"


def email_key(raw):
    """The key an account is unique on: the normalised form for a Gmail
    address, the address lowercased for any other. None for a blank."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    return normalise(raw) or raw.strip().lower()
