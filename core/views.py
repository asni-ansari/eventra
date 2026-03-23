import csv
import os
import textwrap
from decimal import Decimal, InvalidOperation

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from .models import User, StudentProfile, JudgeProfile, Event, Participant, JudgeAllocation, Evaluation, Result, Complaint, Reply, Notification, Criteria
from .forms import StudentRegistrationForm, JudgeRegistrationForm, EventForm, JudgeAllocationForm, MarkEntryForm, ComplaintForm, StudentProfileEditForm, JudgeProfileEditForm, AssignRevaluationForm, CriteriaForm
from django.db.models import Count, Prefetch, Q
from django.utils import timezone
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

def create_notification(user, message):
    Notification.objects.create(user=user, message=message)

def is_admin(user):
    return user.is_authenticated and (user.role == 'admin' or user.is_superuser)

def complaint_thread_queryset():
    return Complaint.objects.select_related(
        'event',
        'student',
        'student__user',
        'assigned_judge',
        'assigned_judge__user',
    ).prefetch_related(
        Prefetch(
            'replies',
            queryset=Reply.objects.select_related('user').order_by('timestamp'),
        )
    )

def judge_related_complaints(judge_profile):
    return complaint_thread_queryset().filter(
        event__judgeallocation__judge=judge_profile,
    ).filter(
        Q(assigned_judge__isnull=True) | Q(assigned_judge=judge_profile)
    ).distinct()

def accessible_complaints_for_user(user):
    if user.role == 'student':
        return complaint_thread_queryset().filter(student=user.studentprofile)
    if user.role == 'judge':
        return judge_related_complaints(user.judgeprofile)
    return complaint_thread_queryset()

def notify_complaint_reply(reply):
    complaint = reply.complaint
    author = reply.user

    if author.role == 'student':
        admins = User.objects.filter(role='admin')
        for admin in admins:
            create_notification(admin, f"New reply from {author.username} on {complaint.reference_id}")
        if complaint.assigned_judge and complaint.assigned_judge.user_id != author.id:
            create_notification(complaint.assigned_judge.user, f"New reply from {author.username} on {complaint.reference_id}")
    else:
        create_notification(complaint.student.user, f"New reply on your {complaint.request_type} ({complaint.reference_id})")

def save_complaint_reply(complaint, user, message):
    reply = Reply.objects.create(
        complaint=complaint,
        user=user,
        message=message,
    )
    notify_complaint_reply(reply)
    return reply

def csv_download_response(filename):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response

def get_assigned_judge_names(allocations):
    return ', '.join(allocation.judge.full_name for allocation in allocations) or 'No judges assigned'

def get_evaluation_total(evaluation):
    if getattr(evaluation, 'total_marks', None) is not None:
        return evaluation.total_marks
    return evaluation.marks or Decimal('0')

def format_score(value):
    text = format(Decimal(str(value)), 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text

def to_json_score_value(value):
    return int(value) if value == value.to_integral_value() else float(value)

def build_criteria_breakdown(evaluations, criteria=None):
    criteria = list(criteria or [])
    ordered_names = []
    totals = {}

    for criterion in criteria:
        ordered_names.append(criterion.name)
        totals[criterion.name] = Decimal('0')

    for evaluation in evaluations:
        for name, value in (evaluation.marks_data or {}).items():
            if name not in totals:
                ordered_names.append(name)
                totals[name] = Decimal('0')
            totals[name] += Decimal(str(value or 0))

    return [
        {
            'name': name,
            'marks': totals[name],
        }
        for name in ordered_names
    ]

def format_criteria_breakdown(breakdown):
    if not breakdown:
        return '-'
    return '; '.join(f"{item['name']}: {format_score(item['marks'])}" for item in breakdown)

def compile_judge_remarks(evaluations):
    remarks = [
        f"{evaluation.judge.full_name}: {evaluation.remarks.strip()}"
        for evaluation in evaluations
        if evaluation.remarks and evaluation.remarks.strip()
    ]
    return ' | '.join(remarks) if remarks else '-'

def build_chatbot_fallback_reply(user, user_message):
    message = user_message.lower()

    if any(greeting in message for greeting in ['hello', 'hi', 'hey']):
        return f"Hello {user.username}. Ask me about events, results, complaints, judging, or how to use Eventra."

    if 'event' in message or 'register' in message:
        if user.role == 'admin':
            return "You can create and manage events from the Admin Dashboard using Manage Events, including criteria and participant tracking."
        if user.role == 'judge':
            return "Your assigned events appear on the Judge Dashboard. Open the score sheet from there to evaluate participants."
        return "You can browse and register for events from the Events section on your dashboard."

    if 'result' in message or 'rank' in message or 'marksheet' in message:
        if user.role == 'student':
            return "Published results and marksheets are available in your dashboard under Results."
        if user.role == 'judge':
            return "Judges do not publish results directly. Admin publishes results after evaluations are complete."
        return "Results can be published from event participant pages, and students will then see them on their dashboards."

    if 'complaint' in message or 'revaluation' in message:
        if user.role == 'student':
            return "You can submit and track complaints from the Complaints section, then continue the discussion in the complaint thread."
        if user.role == 'judge':
            return "Complaint and revaluation threads related to your assigned work are available from your dashboard or the complaints hub."
        return "You can monitor complaint threads, assign judges, and update statuses from the complaints hub."

    if 'score' in message or 'criteria' in message or 'evaluation' in message or 'mark' in message:
        if user.role == 'admin':
            return "Set event-specific criteria from Manage Events, then judges will use the structured score sheet for scoring."
        if user.role == 'judge':
            return "Open a score sheet from your assigned events, enter marks for each criterion, and the total is calculated automatically."
        return "Eventra uses structured score sheets where judges enter marks per criterion and totals are calculated automatically."

    if 'user' in message or 'profile' in message or 'account' in message:
        if user.role == 'admin':
            return "User accounts can be reviewed from Manage Users, and everyone can update their own profile from the Profile page."
        return "You can update your details and password from the Profile page."

    if 'notification' in message or 'alert' in message:
        return "Notifications are available from the bell icon in the top navigation bar."

    if 'how' in message or 'help' in message or 'use' in message:
        return "You can ask about events, score sheets, results, complaints, notifications, or general Eventra workflow."

    return "I'm here to help with Eventra. Ask about events, score sheets, results, complaints, notifications, or how to use the system."

def generate_chatbot_reply(user, user_message):
    fallback_reply = build_chatbot_fallback_reply(user, user_message)
    api_key = os.getenv('OPENAI_API_KEY', '').strip()

    if not api_key:
        return fallback_reply

    try:
        from openai import OpenAI
    except ImportError:
        return fallback_reply

    try:
        client = OpenAI(api_key=api_key)
        response = client.responses.create(
            model='gpt-4o-mini',
            input=[
                {
                    'role': 'system',
                    'content': [
                        {
                            'type': 'text',
                            'text': (
                                "You are Eventra AI Assistant. Answer briefly and helpfully about event management, "
                                "results, complaints, score sheets, and system usage. The current user's role is "
                                f"{user.role}."
                            ),
                        }
                    ],
                },
                {
                    'role': 'user',
                    'content': [{'type': 'text', 'text': user_message}],
                },
            ],
        )
        reply = getattr(response, 'output_text', '').strip()
        return reply or fallback_reply
    except Exception:
        return fallback_reply

def homepage(request):
    # If already logged in, redirect to their dashboard
    if request.user.is_authenticated:
        return redirect('login_redirect')
    return render(request, 'core/homepage.html')

def login_view(request):
    # If already logged in, redirect to their dashboard
    if request.user.is_authenticated:
        return redirect('login_redirect')
    if request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            if user.role == 'admin' or user.is_superuser:
                return redirect('admin_dashboard')
            elif user.role == 'judge':
                return redirect('judge_dashboard')
            elif user.role == 'student':
                return redirect('student_dashboard')
    else:
        form = AuthenticationForm()
    return render(request, 'core/login.html', {'form': form})

@login_required
def login_redirect(request):
    user = request.user
    if user.role == 'admin' or user.is_superuser:
        return redirect('admin_dashboard')
    elif user.role == 'judge':
        return redirect('judge_dashboard')
    elif user.role == 'student':
        return redirect('student_dashboard')
    return redirect('login')

def logout_view(request):
    if request.user.is_authenticated:
        logout(request)
        messages.success(request, 'You have been successfully logged out.')
    return redirect('homepage')

def student_register(request):
    if request.method == 'POST':
        form = StudentRegistrationForm(request.POST)
        if form.is_valid():
            username = form.cleaned_data['username']
            password = form.cleaned_data['password']
            if User.objects.filter(username=username).exists():
                messages.error(request, 'Username already exists')
                return redirect('student_register')
            user = User.objects.create_user(username=username, password=password, role='student')
            profile = form.save(commit=False)
            profile.user = user
            profile.save()
            
            # Notify admin
            admins = User.objects.filter(role='admin')
            for admin in admins:
                create_notification(admin, f"New student registered: {profile.full_name}")
                
            messages.success(request, 'Student registered successfully. You can now login.')
            return redirect('login')
    else:
        form = StudentRegistrationForm()
    return render(request, 'core/student_register.html', {'form': form})

def judge_register(request):
    if request.method == 'POST':
        form = JudgeRegistrationForm(request.POST)
        if form.is_valid():
            username = form.cleaned_data['username']
            password = form.cleaned_data['password']
            if User.objects.filter(username=username).exists():
                messages.error(request, 'Username already exists')
                return redirect('judge_register')
            user = User.objects.create_user(username=username, password=password, role='judge')
            profile = form.save(commit=False)
            profile.user = user
            profile.save()
            messages.success(request, 'Judge registered successfully. You can now login.')
            return redirect('login')
    else:
        form = JudgeRegistrationForm()
    return render(request, 'core/judge_register.html', {'form': form})

@login_required
def profile_view(request):
    user = request.user
    if request.method == 'POST':
        p_form = None
        if user.role == 'student':
            p_form = StudentProfileEditForm(request.POST, instance=user.studentprofile)
        elif user.role == 'judge':
            p_form = JudgeProfileEditForm(request.POST, instance=user.judgeprofile)
            
        pass_form = PasswordChangeForm(user, request.POST)
        
        if 'update_profile' in request.POST:
            if p_form and p_form.is_valid():
                p_form.save()
                messages.success(request, 'Profile updated successfully.')
                return redirect('profile')
        elif 'change_password' in request.POST:
            if pass_form.is_valid():
                user = pass_form.save()
                update_session_auth_hash(request, user)  # Important!
                messages.success(request, 'Your password was successfully updated!')
                return redirect('profile')
            else:
                messages.error(request, 'Please correct the error below.')
    else:
        p_form = None
        if user.role == 'student':
            p_form = StudentProfileEditForm(instance=user.studentprofile)
        elif user.role == 'judge':
            p_form = JudgeProfileEditForm(instance=user.judgeprofile)
        pass_form = PasswordChangeForm(user)

    return render(request, 'core/profile.html', {
        'p_form': p_form,
        'pass_form': pass_form
    })

@login_required
def notifications_view(request):
    notifications = request.user.notifications.all()
    notifications.update(is_read=True)
    return render(request, 'core/notifications.html', {'notifications': notifications})

@login_required
def chatbot(request):
    if request.method == 'POST':
        user_message = request.POST.get('message', '').strip()

        if not user_message:
            return JsonResponse({'response': 'Please enter a message so I can help.'}, status=400)

        reply = generate_chatbot_reply(request.user, user_message)
        return JsonResponse({'response': reply})

    return render(request, 'core/chatbot.html')

# Admin views
@login_required
def admin_dashboard(request):
    if not is_admin(request.user):
        return redirect('login_redirect')
        
    stats = {
        'total_events': Event.objects.count(),
        'total_students': StudentProfile.objects.count(),
        'total_judges': JudgeProfile.objects.count(),
        'pending_complaints': Complaint.objects.filter(status='Pending').count(),
    }
    
    recent_notifications = request.user.notifications.all()[:5]

    if request.method == 'POST':
        form = EventForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Event created successfully.')
            return redirect('admin_dashboard')
    else:
        form = EventForm()
        
    return render(request, 'core/admin_dashboard.html', {
        'form': form,
        'stats': stats,
        'recent_notifications': recent_notifications
    })

@login_required
def manage_events(request):
    if not is_admin(request.user):
        return redirect('login_redirect')

    allocations = JudgeAllocation.objects.select_related('judge', 'judge__user', 'event').order_by('assigned_at', 'judge__full_name')
    events = Event.objects.prefetch_related(
        Prefetch('judgeallocation_set', queryset=allocations)
    ).order_by('date', 'name')
    edit_event = None
    form = EventForm()

    if request.method == 'POST':
        action = request.POST.get('action')
        event_id = request.POST.get('event_id')
        event = None

        if event_id:
            try:
                event = Event.objects.get(id=int(event_id))
            except (TypeError, ValueError, Event.DoesNotExist):
                messages.error(request, 'The selected event could not be found.')
                return redirect('manage_events')

        if action == 'delete' and event:
            event_name = event.name
            event.delete()
            messages.success(request, f'Event "{event_name}" deleted successfully.')
            return redirect('manage_events')

        if action == 'update' and event:
            edit_event = event
            form = EventForm(request.POST, instance=edit_event)
            if form.is_valid():
                form.save()
                messages.success(request, 'Event updated successfully.')
                return redirect('manage_events')
            messages.error(request, 'Please correct the errors below.')
    else:
        edit_event_id = request.GET.get('edit')
        if edit_event_id:
            try:
                edit_event = Event.objects.get(id=int(edit_event_id))
            except (TypeError, ValueError, Event.DoesNotExist):
                messages.error(request, 'The selected event could not be found.')
                return redirect('manage_events')
            form = EventForm(instance=edit_event)

    event_stats = {
        'total_events': Event.objects.count(),
        'total_assignments': JudgeAllocation.objects.count(),
        'events_with_judges': Event.objects.filter(judgeallocation__isnull=False).distinct().count(),
        'events_without_judges': Event.objects.filter(judgeallocation__isnull=True).count(),
        'upcoming': Event.objects.filter(status='upcoming').count(),
        'ongoing': Event.objects.filter(status='ongoing').count(),
        'completed': Event.objects.filter(status='completed').count(),
        'closed': Event.objects.filter(status='closed').count(),
    }
    recent_allocations = JudgeAllocation.objects.select_related('judge', 'event').order_by('-assigned_at')[:5]

    return render(request, 'core/manage_events.html', {
        'events': events,
        'allocations': allocations,
        'form': form,
        'edit_event': edit_event,
        'event_stats': event_stats,
        'recent_allocations': recent_allocations,
    })

@login_required
def manage_criteria(request, event_id):
    if not is_admin(request.user):
        return redirect('login_redirect')

    event = get_object_or_404(Event.objects.prefetch_related('criteria'), id=event_id)
    criteria_list = list(event.criteria.all())
    form = CriteriaForm()

    if request.method == 'POST':
        action = request.POST.get('action', 'add')

        if action == 'delete':
            criterion = get_object_or_404(Criteria, id=request.POST.get('criteria_id'), event=event)
            criterion_name = criterion.name
            criterion.delete()
            messages.success(request, f'Criteria "{criterion_name}" deleted successfully.')
            return redirect('manage_criteria', event_id=event.id)

        form = CriteriaForm(request.POST)
        if form.is_valid():
            criterion = form.save(commit=False)
            criterion.event = event
            criterion.save()
            messages.success(request, f'Criteria "{criterion.name}" added successfully.')
            return redirect('manage_criteria', event_id=event.id)
        messages.error(request, 'Please correct the criteria form below.')

    return render(request, 'core/manage_criteria.html', {
        'event': event,
        'criteria_list': criteria_list,
        'form': form,
        'total_max_marks': sum(criteria.max_marks for criteria in criteria_list),
    })

@login_required
def manage_users(request):
    if not is_admin(request.user):
        return redirect('login_redirect')
    students = StudentProfile.objects.select_related('user').all()
    judges = JudgeProfile.objects.select_related('user').all()
    return render(request, 'core/manage_users.html', {'students': students, 'judges': judges})

@login_required
def edit_user(request, user_id):
    if not is_admin(request.user):
        return redirect('login_redirect')

    managed_user = get_object_or_404(User, id=user_id)

    if managed_user.role == 'judge':
        profile = get_object_or_404(JudgeProfile, user=managed_user)
        form_class = JudgeProfileEditForm
        role_label = 'Judge'
    elif managed_user.role == 'student':
        profile = get_object_or_404(StudentProfile, user=managed_user)
        form_class = StudentProfileEditForm
        role_label = 'Student'
    else:
        messages.error(request, 'Only judge and student accounts can be edited here.')
        return redirect('manage_users')

    if request.method == 'POST':
        form = form_class(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, f'{role_label} updated successfully.')
            return redirect('manage_users')
        messages.error(request, 'Please correct the errors below.')
    else:
        form = form_class(instance=profile)

    return render(request, 'core/edit_user.html', {
        'form': form,
        'managed_user': managed_user,
        'role_label': role_label,
    })

@login_required
def delete_user(request, user_id):
    if not is_admin(request.user):
        return redirect('login_redirect')

    managed_user = get_object_or_404(User, id=user_id)

    if managed_user.role not in ['judge', 'student']:
        messages.error(request, 'Only judge and student accounts can be deleted here.')
        return redirect('manage_users')

    if request.method == 'POST':
        username = managed_user.username
        managed_user.delete()
        messages.success(request, f'User "{username}" deleted successfully.')

    return redirect('manage_users')

@login_required
def report_generation(request):
    if not is_admin(request.user):
        return redirect('login_redirect')
    report_counts = {
        'students': StudentProfile.objects.count(),
        'judges': JudgeProfile.objects.count(),
        'completed_events': Event.objects.filter(status='completed').count(),
        'all_events': Event.objects.count(),
    }

    return render(request, 'core/reports.html', {'report_counts': report_counts})

@login_required
def download_students_report(request):
    if not is_admin(request.user):
        return redirect('login_redirect')

    response = csv_download_response('students_report.csv')
    writer = csv.writer(response)
    writer.writerow([
        'Register Number',
        'Full Name',
        'Username',
        'Department',
        'Year',
        'Email',
        'Contact Number',
    ])

    students = StudentProfile.objects.select_related('user').order_by('register_number', 'full_name')
    for student in students:
        writer.writerow([
            student.register_number,
            student.full_name,
            student.user.username,
            student.department,
            student.year,
            student.email,
            student.contact_number,
        ])

    return response

@login_required
def download_judges_report(request):
    if not is_admin(request.user):
        return redirect('login_redirect')

    response = csv_download_response('judges_report.csv')
    writer = csv.writer(response)
    writer.writerow([
        'Full Name',
        'Username',
        'Department',
        'Email',
        'Contact Number',
    ])

    judges = JudgeProfile.objects.select_related('user').order_by('full_name')
    for judge in judges:
        writer.writerow([
            judge.full_name,
            judge.user.username,
            judge.department,
            judge.email,
            judge.contact_number,
        ])

    return response

@login_required
def download_completed_events_report(request):
    if not is_admin(request.user):
        return redirect('login_redirect')

    response = csv_download_response('completed_events_report.csv')
    writer = csv.writer(response)
    writer.writerow([
        'Event Name',
        'Category',
        'Date',
        'Status',
        'Assigned Judges',
        'Number of Participants',
    ])

    completed_events = Event.objects.filter(status='completed').annotate(
        participant_count=Count('participant', distinct=True)
    ).prefetch_related(
        Prefetch(
            'judgeallocation_set',
            queryset=JudgeAllocation.objects.select_related('judge').order_by('judge__full_name'),
        )
    ).order_by('date', 'name')

    for event in completed_events:
        writer.writerow([
            event.name,
            event.category,
            event.date,
            event.get_status_display(),
            get_assigned_judge_names(event.judgeallocation_set.all()),
            event.participant_count,
        ])

    return response

@login_required
def download_event_details_report(request):
    if not is_admin(request.user):
        return redirect('login_redirect')

    response = csv_download_response('full_event_details_report.csv')
    writer = csv.writer(response)
    writer.writerow([
        'Event Name',
        'Category',
        'Date',
        'Status',
        'Assigned Judge Names',
        'Participant Names',
        'Participant Register Numbers',
        'Marks',
        'Rank',
        'Judge Remarks',
    ])

    events = Event.objects.prefetch_related(
        Prefetch(
            'judgeallocation_set',
            queryset=JudgeAllocation.objects.select_related('judge').order_by('judge__full_name'),
        ),
        Prefetch(
            'participant_set',
            queryset=Participant.objects.select_related('student').prefetch_related(
                Prefetch(
                    'evaluation_set',
                    queryset=Evaluation.objects.select_related('judge').order_by('judge__full_name'),
                )
            ).order_by('student__full_name'),
        ),
    ).order_by('date', 'name')

    result_lookup = {
        result.participant_id: result
        for result in Result.objects.filter(participant__event__in=events).select_related('participant')
    }

    for event in events:
        assigned_judges = get_assigned_judge_names(event.judgeallocation_set.all())
        participants = list(event.participant_set.all())

        if not participants:
            writer.writerow([
                event.name,
                event.category,
                event.date,
                event.get_status_display(),
                assigned_judges,
                '',
                '',
                '',
                '',
                '',
            ])
            continue

        for participant in participants:
            evaluations = list(participant.evaluation_set.all())
            result = result_lookup.get(participant.id)
            marks = result.total_marks if result else (sum((get_evaluation_total(evaluation) for evaluation in evaluations), Decimal('0')) if evaluations else '')
            rank = result.rank if result and result.rank is not None else ''

            writer.writerow([
                event.name,
                event.category,
                event.date,
                event.get_status_display(),
                assigned_judges,
                participant.student.full_name,
                participant.student.register_number,
                marks,
                rank,
                compile_judge_remarks(evaluations),
            ])

    return response

@login_required
def assign_judge(request):
    if request.user.role != 'admin' and not request.user.is_superuser:
        return redirect('login_redirect')
    if request.method == 'POST':
        form = JudgeAllocationForm(request.POST)
        if form.is_valid():
            allocation = form.save()
            create_notification(allocation.judge.user, f"You have been assigned to judge event: {allocation.event.name}")
            return redirect('admin_dashboard')
    else:
        form = JudgeAllocationForm()
    allocations = JudgeAllocation.objects.all()
    return render(request, 'core/assign_judge.html', {'form': form, 'allocations': allocations})

@login_required
def view_participants(request, event_id):
    if not is_admin(request.user):
        return redirect('login_redirect')
    event = get_object_or_404(Event, id=event_id)
    participants = Participant.objects.filter(event=event)
    return render(request, 'core/view_participants.html', {'event': event, 'participants': participants})

@login_required
def publish_results(request, event_id):
    if not is_admin(request.user):
        return redirect('login_redirect')
    event = get_object_or_404(Event, id=event_id)
    participants = Participant.objects.filter(event=event)
    published_at = timezone.now()
    
    for p in participants:
        evals = Evaluation.objects.filter(participant=p)
        if evals.exists():
            total = sum(get_evaluation_total(evaluation) for evaluation in evals)
            result, created = Result.objects.get_or_create(participant=p)
            result.total_marks = total
            result.is_published = True
            result.published_at = published_at
            result.save()
            create_notification(p.student.user, f"Results published for {event.name}")
            
    results = Result.objects.filter(participant__event=event).order_by('-total_marks')
    rank = 1
    for r in results:
        r.rank = rank
        r.save()
        rank += 1
        
    event.status = 'completed'
    event.save()
    messages.success(request, f'Results published for {event.name}')
    if request.POST.get('return_to') == 'view_participants':
        return redirect('view_participants', event_id=event.id)
    return redirect('manage_events')

# Complaints Hub (Admin & General viewing)
@login_required
def complaints_list(request):
    user = request.user
    if user.role == 'student':
        return redirect('student_complaints')
    elif user.role == 'judge':
        complaints = judge_related_complaints(user.judgeprofile).order_by('-created_at')
    else:
        complaints = complaint_thread_queryset().order_by('-created_at')
        
    return render(request, 'core/complaints_list.html', {'complaints': complaints})

@login_required
def complaint_thread(request, complaint_id):
    user = request.user
    complaint = get_object_or_404(accessible_complaints_for_user(user), pk=complaint_id)
    replies = complaint.replies.select_related('user').order_by('timestamp')

    if request.method == 'POST':
        if 'update_status' in request.POST and (user.role == 'admin' or user.is_superuser):
            new_status = request.POST.get('status')
            if new_status:
                complaint.status = new_status
                complaint.save()
                create_notification(complaint.student.user, f"Status of your {complaint.request_type} updated to {new_status}")
                messages.success(request, 'Status updated.')
                return redirect('complaint_thread', complaint_id=complaint.id)

        elif 'assign_judge' in request.POST and (user.role == 'admin' or user.is_superuser):
            assign_form = AssignRevaluationForm(request.POST, instance=complaint)
            if assign_form.is_valid():
                compl = assign_form.save(commit=False)
                compl.status = 'Under Review'
                compl.save()
                if compl.assigned_judge:
                    create_notification(compl.assigned_judge.user, f"Revaluation request {compl.reference_id} assigned to you.")
                messages.success(request, 'Assigned to judge successfully.')
                return redirect('complaint_thread', complaint_id=complaint.id)

        elif 'post_reply' in request.POST:
            if complaint.status == 'Resolved':
                messages.error(request, 'This request has been resolved and the thread is closed.')
            else:
                message = request.POST.get('message', '').strip()
                if not message:
                    messages.error(request, 'Please enter a reply message.')
                else:
                    save_complaint_reply(complaint, user, message)
                    messages.success(request, 'Reply posted.')
                    return redirect('complaint_thread', complaint_id=complaint.id)

    assign_form = AssignRevaluationForm(instance=complaint) if (user.role == 'admin' or user.is_superuser) else None

    return render(request, 'core/complaint_thread.html', {
        'complaint': complaint,
        'replies': replies,
        'assign_form': assign_form,
    })

@login_required
def complaint_detail(request, pk):
    return redirect('complaint_thread', complaint_id=pk)

@login_required
def student_complaints(request):
    if request.user.role != 'student':
        return redirect('login_redirect')

    profile = request.user.studentprofile
    complaints = complaint_thread_queryset().filter(student=profile).order_by('-created_at')

    if request.method == 'POST' and 'post_reply' in request.POST:
        complaint = get_object_or_404(complaints, pk=request.POST.get('complaint_id'))
        message = request.POST.get('message', '').strip()

        if complaint.status == 'Resolved':
            messages.error(request, 'Resolved complaints are closed for further replies.')
        elif not complaint.latest_staff_reply:
            messages.error(request, 'You can reply once a judge or admin has responded to this complaint.')
        elif not message:
            messages.error(request, 'Please enter a response message.')
        else:
            save_complaint_reply(complaint, request.user, message)
            messages.success(request, 'Your response has been sent.')
            return redirect('student_complaints')

    return render(request, 'core/student_complaints.html', {
        'complaints': complaints,
    })

@login_required
def delete_complaint(request, complaint_id):
    if request.user.role != 'student':
        return redirect('login_redirect')

    complaint = get_object_or_404(
        Complaint,
        id=complaint_id,
        student=request.user.studentprofile,
    )

    if complaint.status != 'Pending':
        messages.error(request, 'Only pending complaints can be deleted.')
        return redirect('student_complaints')

    complaint.delete()
    messages.success(request, 'Complaint deleted successfully.')
    return redirect('student_complaints')

# Judge views
@login_required
def judge_dashboard(request):
    if request.user.role != 'judge':
        return redirect('login_redirect')
    judge_profile = request.user.judgeprofile
    allocations = JudgeAllocation.objects.filter(judge=judge_profile)
    events = [a.event for a in allocations]
    revaluations = Complaint.objects.filter(assigned_judge=judge_profile, status__in=['Pending', 'Under Review'])
    return render(request, 'core/judge_dashboard.html', {
        'events': events, 
        'revaluations': revaluations,
        'recent_notifications': request.user.notifications.all()[:5]
    })

@login_required
def mark_entry(request, event_id):
    if request.user.role != 'judge':
        return redirect('login_redirect')
    judge_profile = request.user.judgeprofile
    event = get_object_or_404(Event, id=event_id)
    
    if not JudgeAllocation.objects.filter(judge=judge_profile, event=event).exists():
        return redirect('judge_dashboard')
        
    participants = Participant.objects.filter(event=event).select_related('student').order_by('chest_number')
    criteria = list(event.criteria.all())
    total_max_marks = sum(criteria_item.max_marks for criteria_item in criteria)
    submitted_participant_id = None
    submitted_scores = {}
    submitted_remarks = ''
    
    if request.method == 'POST':
        participant_id = request.POST.get('participant_id')
        participant = get_object_or_404(Participant, id=participant_id, event=event)

        if not criteria:
            messages.error(request, 'Admin must define score sheet criteria before you can enter marks for this event.')
            return redirect('mark_entry', event_id=event.id)

        submitted_participant_id = participant.id
        submitted_remarks = request.POST.get('remarks', '').strip()
        validation_errors = []
        marks_data = {}
        total_marks = Decimal('0')

        for criterion in criteria:
            field_name = f'criteria_{criterion.id}'
            raw_value = request.POST.get(field_name, '').strip()
            submitted_scores[criterion.id] = raw_value

            if raw_value == '':
                validation_errors.append(f'Enter marks for {criterion.name}.')
                continue

            try:
                value = Decimal(raw_value)
            except InvalidOperation:
                validation_errors.append(f'Enter a valid number for {criterion.name}.')
                continue

            if value < 0:
                validation_errors.append(f'{criterion.name} cannot be negative.')
                continue

            if value > Decimal(str(criterion.max_marks)):
                validation_errors.append(f'{criterion.name} cannot exceed {criterion.max_marks}.')
                continue

            marks_data[criterion.name] = to_json_score_value(value)
            total_marks += value

        if validation_errors:
            for error in validation_errors:
                messages.error(request, error)
        else:
            evaluation, created = Evaluation.objects.get_or_create(
                participant=participant,
                judge=judge_profile,
                defaults={'marks': 0, 'marks_data': {}, 'total_marks': 0},
            )
            evaluation.marks_data = marks_data
            evaluation.total_marks = total_marks
            evaluation.marks = total_marks
            evaluation.remarks = submitted_remarks
            evaluation.save()
            messages.success(request, f'Score sheet saved for {participant.student.full_name}.')
            return redirect('mark_entry', event_id=event.id)
        
    evaluations = Evaluation.objects.filter(judge=judge_profile, participant__in=participants)
    eval_dict = {e.participant.id: e for e in evaluations}
    
    participant_data = []
    for p in participants:
        evaluation = eval_dict.get(p.id)
        stored_marks = evaluation.marks_data if evaluation and evaluation.marks_data else {}
        active_scores = submitted_scores if submitted_participant_id == p.id else None
        criteria_inputs = []

        for criterion in criteria:
            input_value = ''
            if active_scores is not None:
                input_value = active_scores.get(criterion.id, '')
            elif criterion.name in stored_marks:
                input_value = stored_marks.get(criterion.name)

            criteria_inputs.append({
                'id': criterion.id,
                'name': criterion.name,
                'max_marks': criterion.max_marks,
                'value': input_value,
            })

        participant_data.append({
            'participant': p,
            'evaluation': evaluation,
            'criteria_inputs': criteria_inputs,
            'remarks_value': submitted_remarks if submitted_participant_id == p.id else (evaluation.remarks if evaluation and evaluation.remarks else ''),
            'stored_total': get_evaluation_total(evaluation) if evaluation else Decimal('0'),
        })
        
    return render(request, 'core/mark_entry.html', {
        'event': event,
        'participant_data': participant_data,
        'criteria': criteria,
        'total_max_marks': total_max_marks,
    })

# Student views
@login_required
def student_dashboard(request):
    if request.user.role != 'student':
        return redirect('login_redirect')
    profile = request.user.studentprofile
    registered_events = Participant.objects.filter(student=profile)
    registered_event_ids = list(registered_events.values_list('event_id', flat=True))
    available_events = Event.objects.filter(status__in=['upcoming', 'Upcoming', 'ongoing', 'Ongoing'])
    recent_notifications = request.user.notifications.all()[:5]
    return render(request, 'core/student_dashboard.html', {
        'registered_events': registered_events, 
        'profile': profile,
        'available_events': available_events,
        'registered_event_ids': registered_event_ids,
        'recent_notifications': recent_notifications
    })

@login_required
def event_list(request):
    if request.user.role != 'student':
        return redirect('login_redirect')
    # Show events available for registration
    events = Event.objects.filter(status__in=['upcoming', 'Upcoming', 'ongoing', 'Ongoing'])
    profile = request.user.studentprofile
    registered_event_ids = list(Participant.objects.filter(student=profile).values_list('event_id', flat=True))
    return render(request, 'core/event_list.html', {'events': events, 'registered_event_ids': registered_event_ids})

@login_required
def register_event(request, event_id):
    if request.user.role != 'student':
        return redirect('login_redirect')
    event = get_object_or_404(Event, id=event_id, status__in=['upcoming', 'Upcoming', 'ongoing', 'Ongoing'])
    profile = request.user.studentprofile
    
    count = Participant.objects.filter(event=event).count()
    chest_number = f"{event.id}-{count+1:03d}"
    
    participant, created = Participant.objects.get_or_create(student=profile, event=event, defaults={'chest_number': chest_number})
    if created:
        messages.success(request, f'Successfully registered for {event.name}')
    else:
        messages.info(request, f'Already registered for {event.name}')
    return redirect('event_list')

@login_required
def result_page(request):
    if request.user.role != 'student':
        return redirect('login_redirect')
    profile = request.user.studentprofile
    results = list(Result.objects.filter(participant__student=profile, is_published=True).select_related(
        'participant__event',
        'participant__student',
    ).prefetch_related(
        Prefetch(
            'participant__evaluation_set',
            queryset=Evaluation.objects.select_related('judge').order_by('judge__full_name'),
        ),
        'participant__event__criteria',
    ))
    all_results = Result.objects.filter(is_published=True).order_by('participant__event', 'rank')
    my_result_rows = []

    for result in results:
        evaluations = list(result.participant.evaluation_set.all())
        criteria_breakdown = build_criteria_breakdown(evaluations, result.participant.event.criteria.all())
        my_result_rows.append({
            'result': result,
            'criteria_breakdown': criteria_breakdown,
        })
    
    events_results = {}
    for r in all_results:
        ev = r.participant.event
        if ev not in events_results:
            events_results[ev] = []
        events_results[ev].append(r)
        
    return render(request, 'core/result_page.html', {'my_result_rows': my_result_rows, 'events_results': events_results})

@login_required
def download_marksheet(request, result_id):
    if request.user.role != 'student':
        return redirect('login_redirect')

    result = get_object_or_404(
        Result.objects.select_related(
            'participant__event',
            'participant__student__user',
        ),
        id=result_id,
        is_published=True,
    )

    if result.participant.student.user_id != request.user.id:
        messages.error(request, 'You can only download your own marksheet.')
        return redirect('result_page')

    evaluations = list(
        Evaluation.objects.filter(participant=result.participant).select_related('judge').order_by('judge__full_name')
    )
    remarks = compile_judge_remarks(evaluations)
    criteria_breakdown = build_criteria_breakdown(evaluations, result.participant.event.criteria.all())
    criteria_breakdown_text = format_criteria_breakdown(criteria_breakdown)
    result_date = timezone.localtime(result.published_at) if result.published_at else timezone.localtime(timezone.now())

    safe_event_name = ''.join(
        character if character.isalnum() else '_'
        for character in result.participant.event.name.lower()
    ).strip('_') or f'event_{result.participant.event_id}'

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = (
        f'attachment; filename="marksheet_{safe_event_name}_{result.participant.student.register_number}.pdf"'
    )

    pdf = canvas.Canvas(response, pagesize=A4)
    width, height = A4
    current_y = height - 60

    pdf.setTitle('Eventra Marksheet')
    pdf.setFont('Helvetica-Bold', 18)
    pdf.drawString(50, current_y, 'Eventra Marksheet')
    current_y -= 18
    pdf.setFont('Helvetica', 11)
    pdf.drawString(50, current_y, 'Official student result document')
    current_y -= 35

    lines = [
        ('Event Name', result.participant.event.name),
        ('Student Name', result.participant.student.full_name),
        ('Register Number', result.participant.student.register_number),
        ('Department', result.participant.student.department),
        ('Criteria Scores', criteria_breakdown_text),
        ('Marks Obtained', result.total_marks),
        ('Rank', result.rank if result.rank is not None else '-'),
        ('Judge Remarks', remarks),
        ('Result Date', result_date.strftime('%d %b %Y, %H:%M')),
    ]

    for label, value in lines:
        wrapped_value = textwrap.wrap(str(value), width=75) or ['-']
        pdf.setFont('Helvetica-Bold', 11)
        pdf.drawString(50, current_y, f'{label}:')
        pdf.setFont('Helvetica', 11)
        pdf.drawString(170, current_y, wrapped_value[0])
        current_y -= 18

        for extra_line in wrapped_value[1:]:
            pdf.drawString(170, current_y, extra_line)
            current_y -= 18

        current_y -= 8
        if current_y < 70:
            pdf.showPage()
            pdf.setFont('Helvetica', 11)
            current_y = height - 60

    pdf.setFont('Helvetica-Oblique', 10)
    pdf.drawString(50, 40, 'Generated by Eventra')
    pdf.save()

    return response

@login_required
def submit_complaint(request):
    if request.user.role != 'student':
        return redirect('login_redirect')
    if request.method == 'POST':
        form = ComplaintForm(request.POST)
        if form.is_valid():
            complaint = form.save(commit=False)
            complaint.student = request.user.studentprofile
            # Check if attempting to revaluate before results
            if complaint.request_type == 'Revaluation':
                res_exists = Result.objects.filter(participant__student=complaint.student, participant__event=complaint.event, is_published=True).exists()
                if not res_exists:
                    messages.error(request, 'You cannot request revaluation for an event whose results are not published yet.')
                    return redirect('submit_complaint')

            complaint.save()
            
            admins = User.objects.filter(role='admin')
            for admin in admins:
                create_notification(admin, f"New {complaint.request_type} submitted by {request.user.username}")
                
            messages.success(request, f'{complaint.request_type} submitted successfully. Ref ID: {complaint.reference_id}')
            return redirect('student_complaints')
    else:
        form = ComplaintForm()
        # Limit events to ones attended
        form.fields['event'].queryset = Event.objects.filter(participant__student=request.user.studentprofile)
    return render(request, 'core/submit_complaint.html', {'form': form})
