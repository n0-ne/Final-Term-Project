from django.urls import path, include
from rest_framework import routers
from . import views

router = routers.DefaultRouter()
router.register('Post', views.IntruderImage)
router.register('return-inspections', views.ReturnInspectionViewSet, basename='return-inspection')

urlpatterns = [
    path('', views.post_list, name='post_list'),
    path('inspection-results/', views.inspection_results, name='inspection_results'),
    path('inspection-results/<int:pk>/', views.inspection_results, name='inspection_result_detail'),
    path('post/<int:pk>/', views.post_detail, name='post_detail'),
    path(
        'post/<int:pk>/acknowledge/',
        views.post_acknowledge,
        name='post_acknowledge',
    ),
    path('post/new/', views.post_new, name='post_new'),
    path('post/<int:pk>/edit/', views.post_edit, name='post_edit'),
    path('js_test/', views.js_test, name='js_test'),
    path('api_root/', include(router.urls)),
]
