from django.contrib import admin
from django.urls import include, path

from accounts import dashboard, manage_views
from accounts import views as accounts_views
from core import views as core_views

admin.site.site_header = "ERIMS Administration"
admin.site.site_title = "ERIMS Admin"
admin.site.index_title = "Emergency Resource & Inventory Management"

urlpatterns = [
    # Public site
    path("", core_views.home, name="home"),
    path("about/", core_views.about, name="about"),
    path("blog/", include("blog.urls")),
    path("files/<uuid:pk>/", core_views.stored_file, name="stored_file"),

    # Sign in / up
    path("signin/", accounts_views.SignInView.as_view(), name="login"),
    path("signout/", accounts_views.sign_out, name="logout"),
    path("signup/", accounts_views.sign_up, name="signup"),
    path("signup/check-username/", accounts_views.check_username, name="check_username"),

    # Profiles
    path("u/<str:username>/", accounts_views.profile_detail, name="profile_detail"),
    path("profile/edit/", accounts_views.profile_edit, name="profile_edit"),
    path("profile/password/", accounts_views.password_change, name="password_change"),
    path("profile/delete/", accounts_views.account_delete, name="account_delete"),
    path("profile/request-role/", accounts_views.role_request_create, name="role_request_create"),
    path("profile/requests/<int:pk>/withdraw/", accounts_views.role_request_withdraw, name="role_request_withdraw"),

    # Staff app
    path("dashboard/", dashboard.dashboard, name="dashboard"),
    path("notifications/", core_views.notifications, name="notifications"),
    path("notifications/<int:pk>/", core_views.notification_open, name="notification_open"),
    path("notifications/read-all/", core_views.notifications_read_all, name="notifications_read_all"),
    path("inventory/", include("inventory.urls")),
    path("emergencies/", include("emergencies.urls")),
    path("procurement/", include("procurement.urls")),

    # Admin tools
    path("manage/requests/", manage_views.access_requests, name="access_requests"),
    path("manage/requests/<int:pk>/", manage_views.access_request_detail, name="access_request_detail"),
    path("manage/invites/", manage_views.invite_codes, name="invite_codes"),
    path("manage/invites/<int:pk>/revoke/", manage_views.invite_revoke, name="invite_revoke"),
    path("manage/users/", manage_views.user_list, name="user_list"),
    path("manage/users/<int:pk>/role/", manage_views.user_change_role, name="user_change_role"),
    path("manage/users/<int:pk>/active/", manage_views.user_toggle_active, name="user_toggle_active"),
    path("manage/activity/", manage_views.activity_log, name="activity_log"),
    path("admin/", admin.site.urls),
]
