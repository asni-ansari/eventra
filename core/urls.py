from django.urls import path, include
from . import views

urlpatterns = [
    path('', views.homepage, name='homepage'),
    path('dashboard/', views.login_redirect, name='login_redirect'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='custom_logout'),
    path('register/student/', views.student_register, name='student_register'),
    path('register/judge/', views.judge_register, name='judge_register'),
    path('profile/', views.profile_view, name='profile'),
    path('notifications/', views.notifications_view, name='notifications'),
    path('chatbot/', views.chatbot, name='chatbot'),
    
    # Complaints & Revaluation (Shared)
    path('complaints/', views.complaints_list, name='complaints_list'),
    path('complaint/<int:complaint_id>/', views.complaint_thread, name='complaint_thread'),
    path('complaint-detail/<int:pk>/', views.complaint_detail, name='complaint_detail'),
    path('my-complaints/', views.student_complaints, name='student_complaints'),
    path('delete_complaint/<int:complaint_id>/', views.delete_complaint, name='delete_complaint'),
    
    # Admin
    path('admin-dashboard/', views.admin_dashboard, name='admin_dashboard'),
    path('manage_events/', views.manage_events, name='manage_events'),
    path('manage_users/', views.manage_users, name='manage_users'),
    path('edit_user/<int:user_id>/', views.edit_user, name='edit_user'),
    path('delete_user/<int:user_id>/', views.delete_user, name='delete_user'),
    path('reports/', views.report_generation, name='report_generation'),
    path('reports/students/', views.download_students_report, name='download_students_report'),
    path('reports/judges/', views.download_judges_report, name='download_judges_report'),
    path('reports/completed-events/', views.download_completed_events_report, name='download_completed_events_report'),
    path('reports/full-event-details/', views.download_event_details_report, name='download_event_details_report'),
    path('assign_judge/', views.assign_judge, name='assign_judge'),
    path('event/<int:event_id>/participants/', views.view_participants, name='view_participants'),
    path('event/<int:event_id>/criteria/', views.manage_criteria, name='manage_criteria'),
    path('event/<int:event_id>/publish/', views.publish_results, name='publish_results'),
    
    # Judge
    path('judge-dashboard/', views.judge_dashboard, name='judge_dashboard'),
    path('event/<int:event_id>/mark_entry/', views.mark_entry, name='mark_entry'),
    
    # Student
    path('student-dashboard/', views.student_dashboard, name='student_dashboard'),
    path('events/', views.event_list, name='event_list'),
    path('event/<int:event_id>/register/', views.register_event, name='register_event'),
    path('results/', views.result_page, name='result_page'),
    path('marksheet/<int:result_id>/', views.download_marksheet, name='download_marksheet'),
    path('submit_complaint/', views.submit_complaint, name='submit_complaint'),
]
