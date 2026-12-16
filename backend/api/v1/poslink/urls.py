from django.urls import path

from . import views

app_name = 'restaurant_link'

urlpatterns = [
    path('plan/', views.PlanView.as_view(), name='plan'),
    path('', views.OverviewView.as_view(), name='overview'),
    path('links/', views.LinkCreateView.as_view(), name='links'),
    path('links/<int:pk>/code/', views.LinkCodeView.as_view(), name='link_code'),
    path('links/<int:pk>/disconnect/', views.LinkDisconnectView.as_view(), name='link_disconnect'),
    path('links/<int:pk>/test/', views.LinkTestView.as_view(), name='link_test'),
    path('stays/<int:pk>/', views.StayView.as_view(), name='stay'),
    path('statement/', views.StatementView.as_view(), name='statement'),
    path('charges/<int:pk>/order/', views.OrderView.as_view(), name='order'),
    path('charges/<int:pk>/order/printed/', views.OrderPrintedView.as_view(), name='order_printed'),
    path('charges/<int:pk>/order/pdf/', views.OrderPdfView.as_view(), name='order_pdf'),
    path('links/<int:pk>/differences/', views.DifferencesView.as_view(), name='differences'),
]
