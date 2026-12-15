from django.urls import path

from . import views as v

urlpatterns = [
    path('settings/', v.SettingsView.as_view()),
    path('rates/', v.RatesView.as_view()),
    path('rates/confirm/', v.ConfirmRatesView.as_view()),
    path('rates/<int:pk>/confirm/', v.ConfirmRatesView.as_view()),
    path('options/', v.OptionsView.as_view()),
    path('employees/', v.EmployeesView.as_view()),
    path('employees/<int:pk>/', v.EmployeeView.as_view()),
    path('employees/<int:pk>/salary/', v.SalaryView.as_view()),
    path('items/', v.ItemsView.as_view()),
    path('items/<int:pk>/', v.ItemView.as_view()),
    path('advances/', v.LoansView.as_view()),
    path('advances/<int:pk>/', v.LoanView.as_view()),
    path('advances/<int:pk>/repay/', v.RepayView.as_view()),
    path('runs/', v.RunsView.as_view()),
    path('runs/<int:pk>/', v.RunView.as_view()),
    path('runs/<int:pk>/inputs/', v.RunInputsView.as_view()),
    path('runs/<int:pk>/service-charge/', v.ServiceChargeView.as_view()),
    path('runs/<int:pk>/calculate/', v.CalculateView.as_view()),
    path('runs/<int:pk>/approve/', v.ApproveView.as_view()),
    path('runs/<int:pk>/paid/', v.PaidView.as_view()),
    path('runs/<int:pk>/reopen/', v.ReopenView.as_view()),
    path('runs/<int:pk>/payments/', v.PaymentsView.as_view()),
    path('payslips/<int:pk>/', v.PayslipView.as_view()),
    path('payslips/<int:pk>/pdf/', v.PayslipView.as_view(pdf=True)),
    path('my-payslips/', v.MyPayslipsView.as_view()),
    path('my-payslips/<int:pk>/', v.MyPayslipView.as_view()),
    path('my-payslips/<int:pk>/pdf/', v.MyPayslipView.as_view(pdf=True)),
    path('reports/<str:kind>/', v.ReportView.as_view()),
]
