from django.db import models
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator
import uuid
from django.utils import timezone

class User(AbstractUser):
    ROLE_CHOICES = (
        ('admin', 'Admin'),
        ('judge', 'Judge'),
        ('student', 'Student'),
    )
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default='student')

class StudentProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, primary_key=True)
    full_name = models.CharField(max_length=100)
    register_number = models.CharField(max_length=20, unique=True)
    department = models.CharField(max_length=50)
    year = models.IntegerField()
    email = models.EmailField()
    contact_number = models.CharField(max_length=15)

    def __str__(self):
        return f"{self.full_name} ({self.register_number})"

class JudgeProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, primary_key=True)
    full_name = models.CharField(max_length=100)
    department = models.CharField(max_length=50)
    email = models.EmailField()
    contact_number = models.CharField(max_length=15)

    def __str__(self):
        return self.full_name

class Event(models.Model):
    STATUS_CHOICES = (
        ('upcoming', 'Upcoming'),
        ('ongoing', 'Ongoing'),
        ('completed', 'Completed'),
        ('closed', 'Closed'),
    )
    name = models.CharField(max_length=100)
    category = models.CharField(max_length=50)
    description = models.TextField()
    date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='upcoming')

    def __str__(self):
        return self.name

class Participant(models.Model):
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE)
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    chest_number = models.CharField(max_length=20, unique=True)

    class Meta:
        unique_together = ('student', 'event')

    def __str__(self):
        return f"{self.chest_number} - {self.student.full_name} ({self.event.name})"

class JudgeAllocation(models.Model):
    judge = models.ForeignKey(JudgeProfile, on_delete=models.CASCADE)
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    assigned_at = models.DateTimeField(auto_now_add=True)
    

    class Meta:
        unique_together = ('judge', 'event')

    def __str__(self):
        return f"{self.judge.full_name} -> {self.event.name}"

class Criteria(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='criteria')
    name = models.CharField(max_length=100)
    max_marks = models.IntegerField(validators=[MinValueValidator(1)])

    class Meta:
        unique_together = ('event', 'name')
        ordering = ['id']

    def __str__(self):
        return f"{self.event.name} - {self.name}"

class Evaluation(models.Model):
    participant = models.ForeignKey(Participant, on_delete=models.CASCADE)
    judge = models.ForeignKey(JudgeProfile, on_delete=models.CASCADE)
    marks = models.DecimalField(max_digits=5, decimal_places=2)
    marks_data = models.JSONField(default=dict, blank=True)
    total_marks = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    remarks = models.TextField(blank=True, null=True)

    class Meta:
        unique_together = ('participant', 'judge')

    def __str__(self):
        return f"{self.participant.chest_number} by {self.judge.full_name}"

class Result(models.Model):
    participant = models.OneToOneField(Participant, on_delete=models.CASCADE)
    total_marks = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    rank = models.IntegerField(null=True, blank=True)
    is_published = models.BooleanField(default=False)
    published_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Result: {self.participant.chest_number}"

class Complaint(models.Model):
    STATUS_CHOICES = (
        ('Pending', 'Pending'),
        ('Under Review', 'Under Review'),
        ('Approved', 'Approved'),
        ('Rejected', 'Rejected'),
        ('Resolved', 'Resolved'),
    )
    TYPE_CHOICES = (
        ('Complaint', 'Complaint'),
        ('Revaluation', 'Revaluation'),
    )
    reference_id = models.CharField(max_length=50, unique=True, blank=True)
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE)
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    request_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='Complaint')
    description = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Pending')
    assigned_judge = models.ForeignKey(JudgeProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_revaluations')
    created_at = models.DateTimeField(default=timezone.now)

    def save(self, *args, **kwargs):
        if not self.reference_id:
            self.reference_id = str(uuid.uuid4()).split('-')[0].upper()
        super().save(*args, **kwargs)

    @property
    def latest_staff_reply(self):
        replies = list(self.replies.all())
        for reply in reversed(replies):
            if reply.user.is_superuser or reply.user.role in {'admin', 'judge'}:
                return reply
        return None

    def __str__(self):
        return f"[{self.reference_id}] {self.request_type} by {self.student.full_name}"

class Reply(models.Model):
    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name='replies')
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    message = models.TextField()
    timestamp = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['timestamp']

    @property
    def created_at(self):
        return self.timestamp

    def __str__(self):
        return f"Reply by {self.user.username} on {self.complaint.reference_id}"

class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    message = models.CharField(max_length=255)
    is_read = models.BooleanField(default=False)
    timestamp = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-timestamp']

    def __str__(self):
        return f"Notification for {self.user.username}"
