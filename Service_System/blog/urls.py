from django.urls import path, include
from django.views.generic import RedirectView
from rest_framework import routers
from . import views

router = routers.DefaultRouter()
router.register('return-inspections', views.ReturnInspectionViewSet, basename='return-inspection')

urlpatterns = [
    path('', RedirectView.as_view(pattern_name='inspection_results'), name='home'),
    path('inspection-results/', views.inspection_results, name='inspection_results'),
    path('inspection-results/<int:pk>/', views.inspection_results, name='inspection_result_detail'),
    path('inspection-results/<int:pk>/detect/', views.detect_inspection, name='detect_inspection'),
    path('inspection-results/<int:pk>/confirm/', views.confirm_return, name='confirm_return'),
    path('api_root/', include(router.urls)),
]
