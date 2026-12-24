from django.contrib.auth.password_validation import MinimumLengthValidator as DjangoMinimumLengthValidator
from django.core.exceptions import ValidationError
from django.utils.translation import ngettext


class MinimumLengthValidator(DjangoMinimumLengthValidator):
    """Mantém a regra e o código do Django com mensagem em português."""

    def validate(self, password, user=None):
        if len(password) < self.min_length:
            raise ValidationError(
                ngettext(
                    "A senha deve ter pelo menos %(min_length)d caractere.",
                    "A senha deve ter pelo menos %(min_length)d caracteres.",
                    self.min_length,
                ),
                code="password_too_short",
                params={"min_length": self.min_length},
            )

    def get_help_text(self):
        return ngettext(
            "A senha deve ter pelo menos %(min_length)d caractere.",
            "A senha deve ter pelo menos %(min_length)d caracteres.",
            self.min_length,
        ) % {"min_length": self.min_length}
