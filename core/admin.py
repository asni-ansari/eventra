from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User, StudentProfile, JudgeProfile, Event, Participant, JudgeAllocation, Evaluation, Result, Complaint

admin.site.register(User, UserAdmin)
admin.site.register(StudentProfile)
admin.site.register(JudgeProfile)
admin.site.register(Event)
admin.site.register(Participant)
admin.site.register(JudgeAllocation)
admin.site.register(Evaluation)
admin.site.register(Result)
admin.site.register(Complaint)
