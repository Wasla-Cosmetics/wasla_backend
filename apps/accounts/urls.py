from django.urls import include, path
from rest_framework.routers import SimpleRouter

from .views import (
    AddressViewSet,
    ChangePasswordView,
    DeleteAccountView,
    GuestUserCreateView,
    LoginView,
    LogoutView,
    RegisterView,
    ResetPasswordView,
    SendOtpView,
    UserProfileView,
    UserViewSet,
    VerifyOtpView,
    VersionedTokenRefreshView,
)

router = SimpleRouter()
router.register(
    "users",
    UserViewSet,
    basename="users",
)
router.register("addresses", AddressViewSet, basename="addresses")

urlpatterns = [
    path("", include(router.urls)),
    path("register/", RegisterView.as_view(), name="register"),
    path("login/", LoginView.as_view(), name="login"),
    path("token/refresh/", VersionedTokenRefreshView.as_view(), name="token_refresh"),
    path("send-otp/", SendOtpView.as_view(), name="send_otp"),
    path("verify-otp/", VerifyOtpView.as_view(), name="verify_otp"),
    path("reset-password/", ResetPasswordView.as_view(), name="reset_password"),
    path("profile/", UserProfileView.as_view(), name="profile"),
    path("change-password/", ChangePasswordView.as_view(), name="change_password"),
    path("delete-account/", DeleteAccountView.as_view(), name="delete-account"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("guest-users/", GuestUserCreateView.as_view(), name="guest-users"),
]
