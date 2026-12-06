from django.urls import path

from apps.dashboard.views.admin import (
    AdminBroadcastView,
    AdminDriverListView,
    AdminHospitalActionView,
    AdminHospitalCreateView,
    AdminHospitalDetailView,
    AdminHospitalImportView,
    AdminHospitalListView,
    AdminLiveMapView,
    AdminMasterDataView,
    AdminMonitorView,
    AdminOverviewView,
    AdminProviderDetailView,
    AdminProviderListView,
    AdminReportExportView,
    AdminReportsView,
    AdminUserListView,
)
from apps.dashboard.views.auth import (
    DashboardHomeRedirectView,
    DashboardLoginView,
    DashboardLogoutView,
)
from apps.dashboard.views.hospital import (
    HospitalAlertsView,
    HospitalBedsView,
    HospitalBloodStockView,
    HospitalFacilitiesView,
    HospitalIncomingView,
    HospitalOverviewView,
    HospitalStaffManageView,
)
from apps.dashboard.views.provider import (
    ProviderDriversView,
    ProviderLiveMapView,
    ProviderOverviewFleetView,
    ProviderTripsView,
)

urlpatterns = [
    path("", DashboardHomeRedirectView.as_view(), name="dashboard-home"),
    path("login/", DashboardLoginView.as_view(), name="dashboard-login"),
    path("logout/", DashboardLogoutView.as_view(), name="dashboard-logout"),
    # Superadmin / Platform Admin portal
    path("admin/", AdminOverviewView.as_view(), name="dashboard-admin-overview"),
    path("admin/hospitals/", AdminHospitalListView.as_view(), name="dashboard-admin-hospitals"),
    path(
        "admin/hospitals/<uuid:pk>/",
        AdminHospitalDetailView.as_view(),
        name="dashboard-admin-hospital-detail",
    ),
    path(
        "admin/hospitals/create/",
        AdminHospitalCreateView.as_view(),
        name="dashboard-admin-hospital-create",
    ),
    path(
        "admin/hospitals/<uuid:pk>/action/",
        AdminHospitalActionView.as_view(),
        name="dashboard-admin-hospital-action",
    ),
    path(
        "admin/hospitals/import/",
        AdminHospitalImportView.as_view(),
        name="dashboard-admin-hospitals-import",
    ),
    path("admin/providers/", AdminProviderListView.as_view(), name="dashboard-admin-providers"),
    path(
        "admin/providers/<uuid:pk>/",
        AdminProviderDetailView.as_view(),
        name="dashboard-admin-provider-detail",
    ),
    path("admin/users/", AdminUserListView.as_view(), name="dashboard-admin-users"),
    path("admin/drivers/", AdminDriverListView.as_view(), name="dashboard-admin-drivers"),
    path("admin/master/", AdminMasterDataView.as_view(), name="dashboard-admin-master"),
    path("admin/live/", AdminLiveMapView.as_view(), name="dashboard-admin-live"),
    path("admin/monitor/", AdminMonitorView.as_view(), name="dashboard-admin-monitor"),
    path("admin/broadcasts/", AdminBroadcastView.as_view(), name="dashboard-admin-broadcasts"),
    path("admin/reports/", AdminReportsView.as_view(), name="dashboard-admin-reports"),
    path(
        "admin/reports/export/<str:kind>/",
        AdminReportExportView.as_view(),
        name="dashboard-admin-report-export",
    ),
    # Hospital portal
    path("hospital/", HospitalOverviewView.as_view(), name="dashboard-hospital-overview"),
    path("hospital/beds/", HospitalBedsView.as_view(), name="dashboard-hospital-beds"),
    path(
        "hospital/facilities/",
        HospitalFacilitiesView.as_view(),
        name="dashboard-hospital-facilities",
    ),
    path(
        "hospital/blood-stock/",
        HospitalBloodStockView.as_view(),
        name="dashboard-hospital-blood-stock",
    ),
    path("hospital/alerts/", HospitalAlertsView.as_view(), name="dashboard-hospital-alerts"),
    path("hospital/incoming/", HospitalIncomingView.as_view(), name="dashboard-hospital-incoming"),
    path("hospital/staff/", HospitalStaffManageView.as_view(), name="dashboard-hospital-staff"),
    # Provider portal
    path("provider/", ProviderOverviewFleetView.as_view(), name="dashboard-provider-fleet"),
    path("provider/drivers/", ProviderDriversView.as_view(), name="dashboard-provider-drivers"),
    path("provider/live/", ProviderLiveMapView.as_view(), name="dashboard-provider-live"),
    path("provider/trips/", ProviderTripsView.as_view(), name="dashboard-provider-trips"),
]
