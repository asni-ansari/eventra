from django import forms
from django.contrib.auth.forms import UserChangeForm
from .models import User, StudentProfile, JudgeProfile, Event, JudgeAllocation, Evaluation, Complaint, Reply, Criteria

class StudentRegistrationForm(forms.ModelForm):
    username = forms.CharField(max_length=150)
    password = forms.CharField(widget=forms.PasswordInput)

    class Meta:
        model = StudentProfile
        fields = ['full_name', 'register_number', 'department', 'year', 'email', 'contact_number']

class JudgeRegistrationForm(forms.ModelForm):
    username = forms.CharField(max_length=150)
    password = forms.CharField(widget=forms.PasswordInput)

    class Meta:
        model = JudgeProfile
        fields = ['full_name', 'department', 'email', 'contact_number']

class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = ['name', 'category', 'description', 'date', 'status']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter event name'}),
            'category': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter event category'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Enter event description'}),
            'date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
        }

class JudgeAllocationForm(forms.ModelForm):
    class Meta:
        model = JudgeAllocation
        fields = ['judge', 'event']

class MarkEntryForm(forms.ModelForm):
    class Meta:
        model = Evaluation
        fields = ['remarks']

class CriteriaForm(forms.ModelForm):
    class Meta:
        model = Criteria
        fields = ['name', 'max_marks']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter criteria name'}),
            'max_marks': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'placeholder': 'Max marks'}),
        }

class ComplaintForm(forms.ModelForm):
    class Meta:
        model = Complaint
        fields = ['event', 'request_type', 'description']

class ReplyForm(forms.ModelForm):
    class Meta:
        model = Reply
        fields = ['message']
        widgets = {
            'message': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Type your reply here...'})
        }

class StudentProfileEditForm(forms.ModelForm):
    class Meta:
        model = StudentProfile
        fields = ['full_name', 'department', 'email', 'contact_number']
        widgets = {
            'full_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter full name'}),
            'department': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter department'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Enter email address'}),
            'contact_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter contact number'}),
        }

class JudgeProfileEditForm(forms.ModelForm):
    class Meta:
        model = JudgeProfile
        fields = ['full_name', 'department', 'email', 'contact_number']
        widgets = {
            'full_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter full name'}),
            'department': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter department'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Enter email address'}),
            'contact_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter contact number'}),
        }

class AssignRevaluationForm(forms.ModelForm):
    class Meta:
        model = Complaint
        fields = ['assigned_judge']
