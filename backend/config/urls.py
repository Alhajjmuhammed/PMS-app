"""
URL configuration for Hotel PMS project.
"""

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.http import JsonResponse
from django.views.generic import RedirectView
from django_ratelimit.decorators import ratelimit
from rest_framework import permissions
from rest_framework.authentication import SessionAuthentication
from drf_yasg.views import get_schema_view
from drf_yasg import openapi

from api.authentication import ExpiringTokenAuthentication
from api.ratelimit import client_ip_key

# API docs are public only when SWAGGER_PUBLIC is true (default: DEBUG only).
# Otherwise they need a staff user, via an admin session or a staff token.
_SWAGGER_PUBLIC = getattr(settings, 'SWAGGER_PUBLIC', False)

# API Documentation
schema_view = get_schema_view(
    openapi.Info(
        title="Hotel PMS API",
        default_version='v1',
        description="Hotel Property Management System REST API",
        terms_of_service="https://www.yourhotel.com/terms/",
        contact=openapi.Contact(email="api@yourhotel.com"),
        license=openapi.License(name="Proprietary"),
    ),
    public=True,
    permission_classes=[permissions.AllowAny] if _SWAGGER_PUBLIC else [permissions.IsAdminUser],
    authentication_classes=[ExpiringTokenAuthentication, SessionAuthentication],
)


def api_root(request):
    """Minimal unauthenticated landing response (no docs redirect)."""
    return JsonResponse({'name': 'Hotel PMS API', 'status': 'ok'})


# Rate limit the Django admin login form (it has no MFA and is outside DRF's
# throttling): 5 POSTs/minute per real client IP and per submitted username.
# Over the limit django-ratelimit raises Ratelimited (a PermissionDenied), so
# the admin answers 403. Must be set before admin.site.urls is evaluated.
if not getattr(admin.site.login, '_pms_ratelimited', False):
    admin.site.login = ratelimit(group='admin-login-username', key='post:username', rate='5/m', method='POST', block=True)(
        ratelimit(group='admin-login-ip', key=client_ip_key, rate='5/m', method='POST', block=True)(admin.site.login)
    )
    admin.site.login._pms_ratelimited = True

urlpatterns = [
    # Admin
    path('admin/', admin.site.urls),
    
    # Health checks
    path('health/', include('apps.core.urls')),
    
    # API Documentation
    path('swagger<format>/', schema_view.without_ui(cache_timeout=0), name='schema-json'),
    path('swagger/', schema_view.with_ui('swagger', cache_timeout=0), name='schema-swagger-ui'),
    path('redoc/', schema_view.with_ui('redoc', cache_timeout=0), name='schema-redoc'),
    path('api/schema/', schema_view.without_ui(cache_timeout=0), name='api-schema'),
    
    # Root: redirect to API docs only when the docs are public
    path('', RedirectView.as_view(url='/swagger/', permanent=False) if _SWAGGER_PUBLIC else api_root),
    
    # API URLs (Primary interface for mobile and web apps)
    path('api/v1/', include('api.v1.urls')),
]

# Serve media files in development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)

# Admin site customization
admin.site.site_header = 'Hotel PMS Administration'
admin.site.site_title = 'Hotel PMS Admin'
admin.site.index_title = 'Welcome to Hotel PMS Administration'
