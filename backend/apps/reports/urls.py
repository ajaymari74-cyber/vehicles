"""Reports URLs."""
from django.urls import path

from apps.reports.views import (
    AdminDashboardAnalyticsView,
    CategoryRevenueView,
    LowStockReportView,
    ReportSummaryView,
    SalesSeriesView,
    StaffPerformanceView,
    TopPartsView,
)

urlpatterns = [
    path("reports/dashboard/", AdminDashboardAnalyticsView.as_view(), name="reports-dashboard"),
    path("reports/summary/", ReportSummaryView.as_view(), name="reports-summary"),
    path("reports/sales/", SalesSeriesView.as_view(), name="reports-sales"),
    path("reports/top-parts/", TopPartsView.as_view(), name="reports-top-parts"),
    path("reports/low-stock/", LowStockReportView.as_view(), name="reports-low-stock"),
    path("reports/category-revenue/", CategoryRevenueView.as_view(), name="reports-category-revenue"),
    path("reports/staff-performance/", StaffPerformanceView.as_view(), name="reports-staff-performance"),
]
