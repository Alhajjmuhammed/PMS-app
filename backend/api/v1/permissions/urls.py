from django.urls import path

from . import views

app_name = 'permissions'

urlpatterns = [
    path('catalogue/', views.CatalogueView.as_view(), name='catalogue'),
    path('me/', views.MyPermissionsView.as_view(), name='me'),
    path('roles/', views.RoleSetListView.as_view(), name='role_sets'),
    path('roles/<str:role>/', views.RoleSetDetailView.as_view(), name='role_set'),
    path('custom-roles/', views.CustomRoleListCreateView.as_view(), name='custom_roles'),
    path('custom-roles/<int:pk>/', views.CustomRoleDetailView.as_view(), name='custom_role'),
    path('users/<int:pk>/custom-role/', views.AssignCustomRoleView.as_view(), name='assign_custom_role'),
    path('users/<int:pk>/preview/', views.UserPermissionsPreviewView.as_view(), name='user_preview'),
    path('modules/', views.ModuleSwitchView.as_view(), name='modules'),
]
