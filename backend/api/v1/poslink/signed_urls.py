from django.urls import path

from . import signed_views as views

app_name = 'pos_link'

urlpatterns = [
    path('connect/', views.ConnectView.as_view(), name='connect'),
    path('ping/', views.PingView.as_view(), name='ping'),
    path('rooms/', views.RoomsView.as_view(), name='rooms'),
    path('quote/', views.QuoteView.as_view(), name='quote'),
    path('charges/', views.ChargesView.as_view(), name='charges'),
    path('charges/<str:key>/', views.ChargeView.as_view(), name='charge'),
    path('charges/<str:key>/reverse/', views.ReverseView.as_view(), name='reverse'),
]
