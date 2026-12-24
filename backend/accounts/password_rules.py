"""A rule for passwords being set, listed in AUTH_PASSWORD_VALIDATORS so every
door that validates one applies it."""
from django.core.exceptions import ValidationError

EDGE_SPACE = "A password cannot start or end with a space."


class NoEdgeSpaceValidator:
    """Sign-in trims what is typed, so a password with a space at either end
    could never be matched."""

    def validate(self, password, user=None):
        if password != password.strip():
            raise ValidationError(EDGE_SPACE, code="password_edge_space")

    def get_help_text(self):
        return EDGE_SPACE
