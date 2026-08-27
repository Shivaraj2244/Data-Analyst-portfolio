from django.urls import path
from . import views

app_name = 'data_management'

urlpatterns = [
    path('', views.DatasetListView.as_view(), name='dataset_list'),
    path('upload/', views.DatasetUploadView.as_view(), name='upload'),
    path('<int:pk>/', views.DatasetDetailView.as_view(), name='dataset_detail'),
    path('<int:pk>/delete/', views.DatasetDeleteView.as_view(), name='dataset_delete'),
]
