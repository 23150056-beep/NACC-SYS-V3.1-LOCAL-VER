from django.urls import path, include
from rest_framework.routers import DefaultRouter
from accounts.admin_overview import AdminOverviewView
from accounts.token_auth import PasswordBoundTokenRefreshView
from accounts.views import (
    LoginView, MeView, ChangePasswordView, UserViewSet, RoleListView, PsychologistListView,
    GoogleLoginView, EmailConfigTestView, GoogleAuthConfigView, SignupView,
    VerifySignupEmailView, ResendSignupEmailCodeView,
    MyProfileView, MyPhotoView, PeoplePhotosView, MyPhoneView, MyEmailNotificationsView, SmsConfigTestView,
    AgencyProfileView,
)

router = DefaultRouter()
router.register("users", UserViewSet, basename="user")

urlpatterns = [
    path("auth/login/", LoginView.as_view(), name="login"),
    path("auth/signup/", SignupView.as_view(), name="signup"),
    path("auth/signup/verify-email/", VerifySignupEmailView.as_view(),
         name="signup-verify-email"),
    path("auth/signup/verify-email/resend/", ResendSignupEmailCodeView.as_view(),
         name="signup-verify-email-resend"),
    # Google Sign-In (staff and psychologists only — see accounts/google_auth.py)
    path("auth/google/", GoogleLoginView.as_view(), name="google-login"),
    path("auth/google/config/", GoogleAuthConfigView.as_view(), name="google-config"),
    # The ISA's console: everything waiting on them, in one request.
    path("admin/overview/", AdminOverviewView.as_view(), name="admin-overview"),
    path("sms-test/", SmsConfigTestView.as_view(), name="sms-test"),
    path("email-test/", EmailConfigTestView.as_view(), name="email-test"),
    path("auth/refresh/", PasswordBoundTokenRefreshView.as_view(), name="token_refresh"),
    path("auth/me/", MeView.as_view(), name="me"),
    # Your own optional details. No id in the path on purpose — see the view.
    path("auth/me/profile/", MyProfileView.as_view(), name="my-profile"),
    # Your own profile picture. No id, same rule.
    path("auth/me/photo/", MyPhotoView.as_view(), name="my-photo"),
    # Which colleagues have a picture (id -> version), for every avatar.
    path("people/photos/", PeoplePhotosView.as_view(), name="people-photos"),
    # Your own mobile number and its verification. No id, same rule.
    path("auth/me/phone/", MyPhoneView.as_view(), name="my-phone"),
    # Which emails you get - one switch each. No id, same rule.
    path("auth/me/email-notifications/", MyEmailNotificationsView.as_view(),
         name="my-email-notifications"),
    # The agency's name, address and head of office. Anyone reads, the ISA writes.
    path("agency-profile/", AgencyProfileView.as_view(), name="agency-profile"),
    path("auth/change-password/", ChangePasswordView.as_view(), name="change-password"),
    path("roles/", RoleListView.as_view(), name="role-list"),
    path("psychologists/", PsychologistListView.as_view(), name="psychologists"),
    path("", include(router.urls)),
]
