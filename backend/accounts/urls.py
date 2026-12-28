from django.urls import path, include
from rest_framework.routers import DefaultRouter
from accounts.admin_overview import AdminOverviewView
from accounts.casework import CaseworkOverviewView, SocialWorkersView
from accounts.code_views import (
    CodeRequestView, CodeVerifyView, SetupView, SignupConfirmView, SignupStartView,
)
from accounts.password_views import MyPasswordCodeView, MyPasswordView
from accounts.reset_views import (
    ForgotPasswordVerifyView, ForgotPasswordView, ResetPasswordView,
)
from accounts.token_auth import PasswordBoundTokenRefreshView
from accounts.views import (
    LoginView, MeView, ChangePasswordView, UserViewSet, RoleListView, PsychologistListView,
    GoogleLoginView, EmailConfigTestView, GoogleAuthConfigView,
    MyProfileView, MyPhotoView, PeoplePhotosView, MyPhoneView, MyEmailNotificationsView, SmsConfigTestView,
    AgencyProfileView, AgencyContactView,
)

router = DefaultRouter()
router.register("users", UserViewSet, basename="user")

urlpatterns = [
    path("auth/login/", LoginView.as_view(), name="login"),
    # Gmail sign-up and emailed-code sign-in (accounts/code_views.py).
    path("auth/signup/start/", SignupStartView.as_view(), name="signup-start"),
    path("auth/signup/confirm/", SignupConfirmView.as_view(), name="signup-confirm"),
    path("auth/code/request/", CodeRequestView.as_view(), name="code-request"),
    path("auth/code/verify/", CodeVerifyView.as_view(), name="code-verify"),
    path("auth/setup/", SetupView.as_view(), name="account-setup"),
    # A forgotten password, no session anywhere (accounts/reset_views.py).
    path("auth/password/forgot/", ForgotPasswordView.as_view(), name="password-forgot"),
    path("auth/password/forgot/verify/", ForgotPasswordVerifyView.as_view(),
         name="password-forgot-verify"),
    path("auth/password/reset/", ResetPasswordView.as_view(), name="password-reset"),
    # Google Sign-In (staff and psychologists only — see accounts/google_auth.py)
    path("auth/google/", GoogleLoginView.as_view(), name="google-login"),
    path("auth/google/config/", GoogleAuthConfigView.as_view(), name="google-config"),
    # The ISA's console: everything waiting on them, in one request.
    path("admin/overview/", AdminOverviewView.as_view(), name="admin-overview"),
    # The casework desk (the ISA and the RACC Officer): the records queues and
    # the workload, with nothing of IT's. And who may hold a record, for the
    # pickers - the user directory (/users/) stays the ISA's.
    path("casework/overview/", CaseworkOverviewView.as_view(), name="casework-overview"),
    path("social-workers/", SocialWorkersView.as_view(), name="social-workers"),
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
    # Make, change or remove your own password; the code that confirms it.
    path("auth/me/password/", MyPasswordView.as_view(), name="my-password"),
    path("auth/me/password/code/", MyPasswordCodeView.as_view(),
         name="my-password-code"),
    # Which emails you get - one switch each. No id, same rule.
    path("auth/me/email-notifications/", MyEmailNotificationsView.as_view(),
         name="my-email-notifications"),
    # The agency's name, address and contact details. Anyone reads, the ISA writes.
    path("agency-profile/", AgencyProfileView.as_view(), name="agency-profile"),
    # Public on purpose: the address and contact details only, for the homepage.
    path("agency-contact/", AgencyContactView.as_view(), name="agency-contact"),
    path("auth/change-password/", ChangePasswordView.as_view(), name="change-password"),
    path("roles/", RoleListView.as_view(), name="role-list"),
    path("psychologists/", PsychologistListView.as_view(), name="psychologists"),
    path("", include(router.urls)),
]
