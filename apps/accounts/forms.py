from django.db import transaction
from unfold.forms import AdminPasswordChangeForm
from unfold.forms import (
    UserChangeForm as UnfoldUserChangeForm,
)
from unfold.forms import (
    UserCreationForm as UnfoldUserCreationForm,
)

from apps.accounts.models import User
from apps.accounts.otp import clear_otp
from apps.accounts.tokens import revoke_user_tokens


class WaslaUserCreationForm(UnfoldUserCreationForm):
    class Meta(UnfoldUserCreationForm.Meta):
        model = User
        fields = ("phone", "email", "full_name", "image")


class WaslaUserChangeForm(UnfoldUserChangeForm):
    class Meta:
        model = User
        fields = "__all__"


class WaslaAdminPasswordChangeForm(AdminPasswordChangeForm):
    @transaction.atomic
    def save(self, commit: bool = True) -> User:
        user = super().save(commit=commit)
        if commit:
            clear_otp(user)
            revoke_user_tokens(user)
        return user
