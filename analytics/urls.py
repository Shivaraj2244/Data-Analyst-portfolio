from django.urls import path
from . import views

app_name = 'analytics'

urlpatterns = [
    path('api/dashboard-data/', views.DashboardDataAPI.as_view(), name='dashboard_data_api'),
    path('api/dataset-summary/', views.DatasetSummaryAPI.as_view(), name='dataset_summary_api'),
    path('api/kpis/', views.KPIsAPI.as_view(), name='kpis_api'),
    path('api/numerical-stats/', views.NumericalStatsAPI.as_view(), name='numerical_stats_api'),
    path('api/categorical-stats/', views.CategoricalStatsAPI.as_view(), name='categorical_stats_api'),
    path('api/correlation-matrix/', views.CorrelationMatrixAPI.as_view(), name='correlation_matrix_api'),
    path('api/time-series/', views.TimeSeriesAPI.as_view(), name='time_series_api'),
    path('api/insights/', views.DatasetInsightsAPI.as_view(), name='dataset_insights_api'),
    path('api/export-report/', views.ExportReportAPI.as_view(), name='export_report_api'),
]
