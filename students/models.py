from django.db import models
from django.utils import timezone
from django.core.exceptions import ValidationError

class Section(models.Model):
    """Section/Level of the institution, e.g., KG, LP, UP, HS, HSS, Degree, Diploma"""
    name = models.CharField(max_length=50, unique=True)
    description = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0, help_text="Order for display sorting")

    class Meta:
        ordering = ['order', 'name']

    def __str__(self):
        return self.name

class Grade(models.Model):
    """Grade/Class, e.g., 11, 12, 1st Year, KG"""
    name = models.CharField(max_length=50, unique=True)
    section = models.ForeignKey(Section, on_delete=models.SET_NULL, null=True, blank=True, related_name='grades')
    order = models.PositiveIntegerField(default=0, help_text="Order for display sorting")
    session_start_date = models.DateField(null=True, blank=True, help_text="Optional class start date for academic session (e.g. June 15)")

    class Meta:
        ordering = ['order', 'name']

    def __str__(self):
        return self.name

class AcademicYear(models.Model):
    """Academic session year, e.g., '2024-2025'"""
    name = models.CharField(max_length=50, help_text="e.g., '2024-2025'")
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    section = models.ForeignKey(Section, on_delete=models.SET_NULL, null=True, blank=True, related_name='academic_years')
    is_active = models.BooleanField(default=False, help_text="Is this the active academic year for its section?")

    class Meta:
        ordering = ['-name']
        unique_together = [['name', 'section']]

    def __str__(self):
        if self.section:
            return f"{self.name} ({self.section.name})"
        return self.name

    def save(self, *args, **kwargs):
        if self.is_active:
            # ensure no other academic year in the SAME section is active
            # (If section is None, ensure no other section=None is active)
            qs = AcademicYear.objects.filter(is_active=True, section=self.section).exclude(pk=self.pk)
            qs.update(is_active=False)
        super().save(*args, **kwargs)

class Division(models.Model):
    """Division like Commerce, Science, Arts, etc. linked under a Grade"""
    grade = models.ForeignKey(Grade, on_delete=models.CASCADE, null=True, blank=True, related_name='divisions')
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    section = models.ForeignKey(Section, on_delete=models.SET_NULL, null=True, blank=True, related_name='divisions')

    class Meta:
        ordering = ['grade', 'name']
        unique_together = [['grade', 'name']]

    def __str__(self):
        if self.grade:
            return f"{self.grade.name} {self.name}"
        return self.name


class Room(models.Model):
    """Room/Classroom"""
    room_number = models.CharField(max_length=50, unique=True)
    capacity = models.PositiveIntegerField(default=40)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ['room_number']

    def __str__(self):
        return f"Room {self.room_number}"


class Student(models.Model):
    """Student model with all categorization fields"""
    STUDENT_TYPE_CHOICES = [
        ('hostel', 'Hostel'),
        ('day_scholar', 'Day Scholar'),
    ]

    student_id = models.CharField(max_length=50, unique=True)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    student_type = models.CharField(max_length=20, choices=STUDENT_TYPE_CHOICES, default='day_scholar')
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    siblings = models.ManyToManyField('self', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)
    advance_balance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    uses_bus = models.BooleanField(default=False, help_text="Designates whether the student uses institutional transport")
    bus_stop = models.ForeignKey('fees.BusStop', on_delete=models.SET_NULL, null=True, blank=True, related_name='students')

    class Meta:
        ordering = ['last_name', 'first_name']

    def __str__(self):
        return f"{self.student_id} - {self.first_name} {self.last_name}"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    @property
    def current_enrollment(self):
        """Returns the enrollment for the currently active academic year."""
        return self.enrollments.filter(academic_year__is_active=True).first()

    @property
    def grade(self):
        """Returns the grade from the current active enrollment."""
        enrollment = self.current_enrollment
        return enrollment.grade if enrollment else ""

    @property
    def division(self):
        """Returns the division from the current active enrollment."""
        enrollment = self.current_enrollment
        return enrollment.division if enrollment else None

    @property
    def class_name(self):
        """Returns the class & division name from the current active enrollment."""
        enrollment = self.current_enrollment
        if enrollment and enrollment.grade:
            g_name = enrollment.grade.name
            d_name = enrollment.division.name if enrollment.division else "No Division"
            return f"{g_name} - {d_name}"
        return "Unassigned"

class Alumni(models.Model):
    """Stores post-graduation details for alumni students"""
    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name='alumni_record')
    graduation_year = models.CharField(max_length=4)
    current_status = models.CharField(max_length=200, blank=True, help_text="e.g. Higher Studies, Employed, Searching")
    company_or_institution = models.CharField(max_length=200, blank=True)
    remarks = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-graduation_year', 'student__first_name']
        verbose_name_plural = 'Alumni'

    def __str__(self):
        return f"{self.student.full_name} (Batch {self.graduation_year})"


class AlumniRegistry(models.Model):
    """Collected Alumni records saved in excel and uploaded in bulk"""
    alumni_id = models.CharField(max_length=60, blank=True, null=True, db_index=True, verbose_name="Alumni ID")
    sl_no = models.CharField(max_length=60, blank=True, null=True, verbose_name="Sl No")
    name = models.CharField(max_length=200, db_index=True, verbose_name="Name of Student")
    phone_number = models.CharField(max_length=50, blank=True, null=True, verbose_name="Phone Number")
    course = models.CharField(max_length=150, blank=True, null=True, db_index=True, verbose_name="Course")
    admission_year = models.CharField(max_length=50, blank=True, null=True, db_index=True, verbose_name="Admission Year")
    remarks = models.TextField(blank=True, null=True, verbose_name="Remarks")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['alumni_id', 'sl_no', 'name']
        verbose_name = 'Alumni Registry Record'
        verbose_name_plural = 'Alumni Registry Records'

    def __str__(self):
        return f"{self.alumni_id or 'ALM'} - {self.name} ({self.course or 'General'})"



class Enrollment(models.Model):
    """Enrollment mapping a student to an AcademicYear, grade, division, and room"""
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='enrollments')
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name='enrollments')
    section = models.ForeignKey('Section', on_delete=models.SET_NULL, null=True, blank=True)
    grade = models.ForeignKey(Grade, on_delete=models.SET_NULL, null=True, blank=True, related_name='enrollments')
    division = models.ForeignKey(Division, on_delete=models.SET_NULL, null=True, blank=True)
    room = models.ForeignKey(Room, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-academic_year__name', 'grade', 'division', 'student__last_name']
        unique_together = [['student', 'academic_year']]
        
    def __str__(self):
        return f"{self.student.full_name} - {self.academic_year.name} ({self.grade})"

    @property
    def class_name(self):
        if self.grade and self.division:
            return f"{self.grade.name} - {self.division.name}"
        elif self.grade:
            return f"{self.grade.name} - No Division"
        return "Unassigned"


class Period(models.Model):
    """Period/Subject for period-wise attendance"""
    name = models.CharField(max_length=100)
    start_time = models.TimeField()
    end_time = models.TimeField()
    description = models.TextField(blank=True)

    class Meta:
        ordering = ['start_time']

    def __str__(self):
        return f"{self.name} ({self.start_time} - {self.end_time})"


class Activity(models.Model):
    """Other activities for activity-based attendance"""
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    date = models.DateField()
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)

    class Meta:
        ordering = ['-date', 'name']
        verbose_name_plural = 'Activities'

    def __str__(self):
        return f"{self.name} - {self.date}"


class Attendance(models.Model):
    """Attendance model supporting multiple attendance types per day"""
    ATTENDANCE_TYPE_CHOICES = [
        ('daily', 'Daily Attendance'),
        ('period', 'Period Attendance'),
        ('activity', 'Activity Attendance'),
    ]

    STATUS_CHOICES = [
        ('present', 'Present'),
        ('absent', 'Absent'),
        ('late', 'Late'),
        ('excused', 'Excused'),
    ]

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='attendances')
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name='attendances')
    date = models.DateField(default=timezone.now)
    attendance_type = models.CharField(max_length=20, choices=ATTENDANCE_TYPE_CHOICES)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='present')

    # For period attendance
    period = models.ForeignKey(Period, on_delete=models.SET_NULL, null=True, blank=True)

    # For activity attendance
    activity = models.ForeignKey(Activity, on_delete=models.SET_NULL, null=True, blank=True)

    # Additional fields
    remarks = models.TextField(blank=True)
    marked_by = models.CharField(max_length=100, blank=True)  # Name of person who marked attendance
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', 'enrollment', 'student']
        # Note: Unique constraints are handled in the view logic
        # Multiple attendance types can exist for same student on same day
        indexes = [
            models.Index(fields=['student', 'date']),
            models.Index(fields=['enrollment', 'date']),
            models.Index(fields=['date', 'attendance_type']),
            models.Index(fields=['student', 'date', 'attendance_type']),
            models.Index(fields=['enrollment', 'date', 'attendance_type']),
        ]

    def __str__(self):
        type_display = self.get_attendance_type_display()
        if self.period:
            return f"{self.student} - {type_display} - {self.period} - {self.date}"
        elif self.activity:
            return f"{self.student} - {type_display} - {self.activity} - {self.date}"
        return f"{self.student} - {type_display} - {self.date}"

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.attendance_type == 'period' and not self.period:
            raise ValidationError({'period': 'Period is required for period attendance.'})
        if self.attendance_type == 'activity' and not self.activity:
            raise ValidationError({'activity': 'Activity is required for activity attendance.'})
        if self.attendance_type == 'daily' and (self.period or self.activity):
            raise ValidationError('Daily attendance should not have period or activity.')


class HostelMovement(models.Model):
    """Hostel student movement record (departure and arrival)"""
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='hostel_movements',
                                limit_choices_to={'student_type': 'hostel'})

    # Departure Part
    departure_date = models.DateField(default=timezone.now)
    departure_time = models.TimeField(default=timezone.now)
    escorting_person = models.CharField(max_length=200, blank=True, default='')
    reason = models.TextField(blank=True, default='')

    # Arrival Part
    expected_return_date = models.DateField(null=True, blank=True)
    arrival_date = models.DateField(null=True, blank=True)
    arrival_time = models.TimeField(null=True, blank=True)
    return_escorting_person = models.CharField(max_length=200, blank=True, default='')
    sign = models.CharField(max_length=200, blank=True, default='')  # Student signature or name

    # Status
    is_returned = models.BooleanField(default=False)

    # Additional fields
    remarks = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-departure_date', '-departure_time']
        indexes = [
            models.Index(fields=['student', 'departure_date']),
            models.Index(fields=['is_returned']),
        ]

    def __str__(self):
        status = "Returned" if self.is_returned else "Not Returned"
        return f"{self.student} - {self.departure_date} ({status})"

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.is_returned and self.arrival_date and self.departure_date:
            if self.arrival_date < self.departure_date:
                raise ValidationError({'arrival_date': 'Arrival date cannot be before departure date.'})


class HostelActivity(models.Model):
    """Hostel activities for activity-based hostel attendance (e.g. Fajr, Maghrib, Study Hall, Roll Call)"""
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    time_slot = models.CharField(max_length=100, blank=True, help_text="e.g. 05:30 AM or 08:30 PM - 10:00 PM")
    icon = models.CharField(max_length=50, default="fa-calendar-check", blank=True, help_text="FontAwesome icon name e.g. fa-mosque, fa-book-open, fa-moon, fa-sun, fa-bed, fa-utensils")
    color = models.CharField(max_length=30, default="#6366f1", blank=True, help_text="Accent color hex e.g. #6366f1, #10b981, #f59e0b, #ec4899, #8b5cf6")
    order = models.PositiveIntegerField(default=0, help_text="Order for button display")
    is_active = models.BooleanField(default=True, help_text="Designates whether this activity is active for attendance")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', 'name']
        verbose_name = "Hostel Activity"
        verbose_name_plural = "Hostel Activities"

    def __str__(self):
        if self.time_slot:
            return f"{self.name} ({self.time_slot})"
        return self.name


class HostelAttendance(models.Model):
    """Attendance records for hostel students per activity per date"""
    STATUS_CHOICES = [
        ('present', 'Present'),
        ('absent', 'Absent'),
        ('late', 'Late'),
        ('excused', 'Excused / Away'),
    ]

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='hostel_attendances',
                                limit_choices_to={'student_type': 'hostel'})
    activity = models.ForeignKey(HostelActivity, on_delete=models.CASCADE, related_name='attendances')
    date = models.DateField(default=timezone.now)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='present')
    remarks = models.TextField(blank=True)
    marked_by = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', 'activity__order', 'student__last_name']
        unique_together = [['student', 'activity', 'date']]
        indexes = [
            models.Index(fields=['student', 'date']),
            models.Index(fields=['activity', 'date']),
            models.Index(fields=['date', 'status']),
        ]
        verbose_name = "Hostel Attendance"
        verbose_name_plural = "Hostel Attendances"

    def __str__(self):
        return f"{self.student.full_name} - {self.activity.name} ({self.date}) : {self.get_status_display()}"


class ExamType(models.Model):
    """Exam types like Quarterly, Half Yearly, Annual, etc."""
    SUBJECT_TYPE_CHOICES = [
        ('all', 'All Subjects'),
        ('hadiya', 'Hadiya (Islamic)'),
        ('division', 'Division Specific'),
    ]
    
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    subject_type = models.CharField(max_length=20, choices=SUBJECT_TYPE_CHOICES, default='all', help_text="Filter subjects shown during mark entry for this exam")
    section = models.ForeignKey(Section, on_delete=models.SET_NULL, null=True, blank=True, related_name='exam_types')
    order = models.PositiveIntegerField(default=0, help_text="Order for display")
    is_published = models.BooleanField(default=False, help_text="Designates whether the exam results are visible to students.")
    subjects = models.ManyToManyField('Subject', blank=True, related_name='exam_types', help_text="Specific subjects allowed for this exam. If none selected, all matching subjects are allowed.")

    class Meta:
        ordering = ['order', 'name']

    def __str__(self):
        return self.name


class Subject(models.Model):
    """Subjects for different grades and divisions"""
    SUBJECT_TYPE_CHOICES = [
        ('hadiya', 'Hadiya (Islamic)'),
        ('division', 'Division Specific'),
    ]

    name = models.CharField(max_length=200)
    subject_type = models.CharField(max_length=20, choices=SUBJECT_TYPE_CHOICES)
    grade = models.ForeignKey(Grade, on_delete=models.CASCADE, related_name='subjects', null=True)
    division = models.ForeignKey(Division, on_delete=models.CASCADE, null=True, blank=True,
                                 help_text="Required for division-specific subjects, leave blank for Hadiya")
    section = models.ForeignKey(Section, on_delete=models.SET_NULL, null=True, blank=True, related_name='subjects')
    code = models.CharField(max_length=20, blank=True, help_text="Subject code")
    max_marks = models.PositiveIntegerField(default=100, help_text="Maximum marks for this subject")
    pass_marks = models.PositiveIntegerField(default=30, help_text="Minimum passing marks for this subject")
    description = models.TextField(blank=True)
    is_common_subject = models.BooleanField(default=False, help_text="Is this subject taught jointly across multiple divisions/classes?")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['grade', 'subject_type', 'name']
        unique_together = [['name', 'grade', 'division', 'subject_type']]

    def __str__(self):
        if self.division:
            return f"{self.name} - {self.grade} ({self.division.name})"
        return f"{self.name} - {self.grade} ({self.get_subject_type_display()})"


class ExamSubjectMaxMark(models.Model):
    """Defines the maximum and passing marks for a specific subject in a specific exam type.
    If no record exists for an exam+subject pair, Subject.max_marks / Subject.pass_marks is used as fallback."""
    exam_type = models.ForeignKey(ExamType, on_delete=models.CASCADE, related_name='subject_max_marks')
    subject   = models.ForeignKey(Subject,  on_delete=models.CASCADE, related_name='exam_max_marks')
    max_marks = models.PositiveIntegerField(default=100, help_text="Maximum marks for this subject in this exam")
    pass_marks = models.PositiveIntegerField(null=True, blank=True, help_text="Passing marks for this subject in this exam (overrides Subject.pass_marks)")

    class Meta:
        unique_together = [['exam_type', 'subject']]
        ordering = ['exam_type', 'subject__grade', 'subject__name']
        verbose_name = "Exam Subject Max Mark"
        verbose_name_plural = "Exam Subject Max Marks"

    def __str__(self):
        pm_str = f" [Pass: {self.pass_marks}]" if self.pass_marks else ""
        return f"{self.exam_type.name} | {self.subject.name} → {self.max_marks}{pm_str}"


class MarkEntry(models.Model):
    """Mark entry for students in exams"""
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='mark_entries')
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name='mark_entries')
    exam_type = models.ForeignKey(ExamType, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    marks_obtained = models.DecimalField(max_digits=5, decimal_places=2)
    max_marks = models.DecimalField(max_digits=5, decimal_places=2, default=100)
    pass_marks = models.DecimalField(max_digits=5, decimal_places=2, default=30)
    exam_date = models.DateField(null=True, blank=True)
    remarks = models.TextField(blank=True)
    entered_by = models.CharField(max_length=100, blank=True)
    is_absent = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-exam_date', 'enrollment', 'student', 'subject']
        unique_together = [['student', 'exam_type', 'subject']]  # Will be updated to enrollment later
        indexes = [
            models.Index(fields=['student', 'exam_type']),
            models.Index(fields=['enrollment', 'exam_type']),
            models.Index(fields=['exam_type', 'subject']),
        ]

    def __str__(self):
        if self.is_absent:
            return f"{self.student} - {self.exam_type} - {self.subject} - ABSENT"
        return f"{self.student} - {self.exam_type} - {self.subject} - {self.marks_obtained}/{self.max_marks}"

    @property
    def percentage(self):
        """Calculate percentage"""
        if self.is_absent:
            return 0
        if self.max_marks > 0:
            return (self.marks_obtained / self.max_marks) * 100
        return 0

    @property
    def is_passed(self):
        """Check if student passed this subject"""
        if self.is_absent:
            return False
        if self.pass_marks is not None and float(self.pass_marks) > 0:
            return float(self.marks_obtained) >= float(self.pass_marks)
        return self.percentage >= 30

    @property
    def grade_letter(self):
        """Calculate grade letter"""
        if self.is_absent:
            return 'AB'
        if not self.is_passed:
            return 'F'
        percentage = self.percentage
        if percentage >= 87.5:
            return 'A+'
        elif percentage >= 75:
            return 'A'
        elif percentage >= 62.5:
            return 'B+'
        elif percentage >= 50:
            return 'B'
        elif percentage >= 37.5:
            return 'C+'
        elif percentage >= 30:
            return 'C'
        else:
            return 'F'


class ProgressReport(models.Model):
    """Progress report for a student in a specific exam"""
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='progress_reports')
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name='progress_reports')
    exam_type = models.ForeignKey(ExamType, on_delete=models.CASCADE)
    academic_year = models.CharField(max_length=20, blank=True)  # Legacy string
    total_marks_obtained = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    total_max_marks = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    overall_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    overall_grade = models.CharField(max_length=5, blank=True)
    rank = models.PositiveIntegerField(null=True, blank=True)
    remarks = models.TextField(blank=True)
    generated_at = models.DateTimeField(auto_now_add=True)
    generated_by = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ['-generated_at', 'student']
        unique_together = [['student', 'exam_type', 'academic_year']]

    def __str__(self):
        return f"{self.student} - {self.exam_type} - {self.academic_year}"

    def calculate_totals(self):
        """Calculate total marks and percentage from mark entries"""
        mark_entries = MarkEntry.objects.filter(
            student=self.student,
            exam_type=self.exam_type
        )
        self.total_marks_obtained = sum(entry.marks_obtained for entry in mark_entries)
        self.total_max_marks = sum(entry.max_marks for entry in mark_entries)
        if self.total_max_marks > 0:
            self.overall_percentage = (self.total_marks_obtained / self.total_max_marks) * 100
        else:
            self.overall_percentage = 0

        # Calculate overall grade
        percentage = float(self.overall_percentage)
        if percentage >= 90:
            self.overall_grade = 'A+'
        elif percentage >= 80:
            self.overall_grade = 'A'
        elif percentage >= 70:
            self.overall_grade = 'B+'
        elif percentage >= 60:
            self.overall_grade = 'B'
        elif percentage >= 50:
            self.overall_grade = 'C+'
        elif percentage >= 40:
            self.overall_grade = 'C'
        else:
            self.overall_grade = 'F'

# students/models.py  (or attendance app)

class Holiday(models.Model):
    date = models.DateField(unique=True)
    title = models.CharField(max_length=100)
    is_optional = models.BooleanField(default=False)
    is_working_day = models.BooleanField(default=False, help_text="Set to True to make this date a working day (e.g. 2nd Saturday or Sunday class)")
    grades = models.ManyToManyField('Grade', blank=True, related_name='holidays', help_text="Specific classes/grades. Leave empty to apply to ALL classes.")

    def __str__(self):
        day_type = 'Working Day' if self.is_working_day else 'Holiday'
        return f"{self.date} - {self.title} [{day_type}] ({self.applicable_grades_display})"

    @property
    def applicable_grades_display(self):
        if self.pk and self.grades.exists():
            return ", ".join([g.name for g in self.grades.all()])
        return "All Classes"


class GlobalSettings(models.Model):
    """Singleton model for system-wide settings"""
    common_interview_date = models.DateTimeField(null=True, blank=True, help_text="Common date and time for all interviews")
    whatsapp_message_template = models.TextField(
        default="We have received your application. Your application number is {app_no}. You can check your application status directly by clicking this link: {status_link}",
        help_text="Available placeholders: {name}, {app_no}, {status_link}"
    )
    suspend_student_fees = models.BooleanField(default=False, help_text="Suspend student portal fee section for maintenance")
    admission_academic_year = models.ForeignKey(
        'AcademicYear',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='admissions_active_setting',
        help_text="Current academic year for open admissions/enquiry form"
    )
    is_admission_open = models.BooleanField(
        default=True,
        help_text="Enable or disable public online admission application form"
    )

    def save(self, *args, **kwargs):
        self.pk = 1 # Ensure only one instance exists
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, created = cls.objects.get_or_create(pk=1)
        return obj

class Enquiry(models.Model):
    """Model to store prospective student enquiries and interview tokens"""
    STATUS_CHOICES = [
        ('Pending', 'Pending'),
        ('Received', 'Application Received'),
        ('Token Generated', 'Token Generated'),
        ('Enrolled', 'Enrolled'),
        ('Rejected', 'Rejected'),
    ]

    name = models.CharField(max_length=100)
    application_number = models.CharField(max_length=50, unique=True, blank=True, null=True, help_text="Auto-generated application number")
    phone = models.CharField(max_length=15)
    course = models.ForeignKey('Division', on_delete=models.SET_NULL, null=True, blank=True)
    district = models.CharField(max_length=100)
    academic_year = models.ForeignKey('AcademicYear', on_delete=models.SET_NULL, null=True, blank=True)
    section = models.ForeignKey('Section', on_delete=models.SET_NULL, null=True, blank=True) # Assuming it can still be None initially but we mandate it in forms
    
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Pending')
    token_number = models.IntegerField(null=True, blank=True)
    interview_date = models.DateTimeField(null=True, blank=True, help_text="Scheduled date and time for the interview")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Enquiries'

    def __str__(self):
        return f"{self.application_number or 'Pending'} - {self.name} - {self.phone} ({self.status})"

    def save(self, *args, **kwargs):
        if not self.application_number:
            # Need to create it: Section First Letter + YY + MM + Count
            today = timezone.now().date()
            year_str = today.strftime('%y') # e.g. '26'
            month_str = today.strftime('%m') # e.g. '03'
            
            section_letter = 'X' # Default if no section
            if self.section and self.section.name:
                section_letter = self.section.name.strip()[0].upper()
                
            # Find the count for this month and year and section letter
            # We can count how many enquiries exist for this month/year/section
            prefix = f"{section_letter}{year_str}{month_str}"
            
            # Count enquiries starting with this prefix
            count = Enquiry.objects.filter(application_number__startswith=prefix).count()
            
            # Format count as 2 digits minimally (01, 02, etc.)
            count_str = f"{count + 1:02d}"
            self.application_number = f"{prefix}{count_str}"
            
        super().save(*args, **kwargs)

from django.contrib.auth.models import User
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver

class UserProfile(models.Model):
    ROLE_CHOICES = [
        ('admin', 'Admin'),
        ('teacher', 'Teacher'),
        ('accountant', 'Accountant'),
        ('ntstaff', 'Non-Teaching Staff'),
        ('student', 'Student/Parent'),
    ]
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='ntstaff')
    
    # Only populated if role == 'student'
    student_record = models.OneToOneField('Student', on_delete=models.SET_NULL, null=True, blank=True, related_name='user_profile')
    initial_password = models.CharField(max_length=128, blank=True, null=True, help_text="Stored password for reference by Admin")

    def __str__(self):
        return f"{self.user.username} - {self.get_role_display()}"

@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.create(user=instance)

@receiver(post_save, sender=User)
def save_user_profile(sender, instance, **kwargs):
    if hasattr(instance, 'profile'):
        instance.profile.save()

@receiver([post_save, post_delete], sender=MarkEntry)
def update_progress_report_on_mark_change(sender, instance, **kwargs):
    """Automatically update ProgressReport totals and grades when a MarkEntry is created, updated, or deleted."""
    try:
        reports = ProgressReport.objects.filter(
            student=instance.student,
            exam_type=instance.exam_type
        )
        for report in reports:
            report.calculate_totals()
            report.save(update_fields=['total_marks_obtained', 'total_max_marks', 'overall_percentage', 'overall_grade'])
    except Exception:
        pass


# --- Job Vacancy System ---

class JobOpening(models.Model):
    """Model to store job vacancy announcements"""
    title = models.CharField(max_length=200)
    role = models.CharField(max_length=100, blank=True, help_text="e.g. Teacher, Admin, Accountant")
    eligibility = models.TextField(blank=True, help_text="Qualification and experience requirements")
    description = models.TextField()
    announced_date = models.DateField(default=timezone.now)
    validity = models.DateField(null=True, blank=True, help_text="Application deadline")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-announced_date', '-created_at']

    def __str__(self):
        return self.title

class JobApplication(models.Model):
    """Model to store applications submitted for job vacancies"""
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('reviewed', 'Reviewed'),
        ('shortlisted', 'Shortlisted'),
        ('rejected', 'Rejected'),
        ('hired', 'Hired'),
    ]

    job = models.ForeignKey(JobOpening, on_delete=models.CASCADE, related_name='applications')
    application_number = models.CharField(max_length=20, unique=True, editable=False, null=True)
    full_name = models.CharField(max_length=200)
    email = models.EmailField()
    phone = models.CharField(max_length=20)
    qualification = models.CharField(max_length=200)
    experience = models.CharField(max_length=100, blank=True)
    resume = models.FileField(upload_to='resumes/', null=True, blank=True)
    cover_letter = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-submitted_at']

    def __str__(self):
        return f"{self.application_number or 'PENDING'} - {self.full_name}"

    def save(self, *args, **kwargs):
        if not self.application_number:
            # Format: HR-YYMM-XX
            today = timezone.now().date()
            prefix = f"HR-{today.strftime('%y%m')}-"
            
            # Count existing applications for this month
            count = JobApplication.objects.filter(application_number__startswith=prefix).count()
            self.application_number = f"{prefix}{count + 1:03d}"
            
        super().save(*args, **kwargs)

class LandingPageStats(models.Model):
    """Model to store landing page statistics like visitor count"""
    visit_count = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name_plural = "Landing Page Stats"

    def __str__(self):
        return f"Visitor Count: {self.visit_count}"


class StudentFace(models.Model):
    """Stores face recognition embeddings and snapshot for students"""
    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name='face_profile')
    embedding = models.TextField(help_text="128-dimensional face embedding array as JSON string")
    photo = models.TextField(blank=True, help_text="Base64 encoded cropped face snapshot image")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Student Face Profile"
        verbose_name_plural = "Student Face Profiles"

    def __str__(self):
        return f"Face Profile - {self.student}"


class NewsTickerItem(models.Model):
    """Model to store landing page news ticker announcements for admin CRUD"""
    title = models.CharField(max_length=200, help_text="Short label or title for admin reference")
    content = models.TextField(help_text="The announcement text displayed in the landing page ticker")
    icon = models.CharField(max_length=50, default="🚀", blank=True, help_text="Emoji or icon (e.g. 📢, 🏆, ✨, 📱)")
    link = models.CharField(max_length=500, blank=True, help_text="Optional URL link (e.g. /results/ or https://...)")
    text_color = models.CharField(max_length=30, default="#25D366", help_text="Text highlight color code (e.g. #25D366, #f1c40f)")
    is_active = models.BooleanField(default=True, help_text="Toggle to show/hide this ticker on the landing page")
    order = models.IntegerField(default=0, help_text="Order index (lower values appear first)")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', '-created_at']
        verbose_name = "News Ticker Item"
        verbose_name_plural = "News Ticker Items"

    def __str__(self):
        return f"{self.icon} {self.title} ({'Active' if self.is_active else 'Disabled'})"


class PeriodTiming(models.Model):
    """Defines time slots for periods and breaks across the school day."""
    name = models.CharField(max_length=100, help_text="e.g. Period 1, Morning Break, Period 4")
    start_time = models.TimeField()
    end_time = models.TimeField()
    period_order = models.PositiveIntegerField(default=1, help_text="Display order (1, 2, 3...)")
    is_break = models.BooleanField(default=False, help_text="Set to True for recess/lunch break")

    class Meta:
        ordering = ['period_order', 'start_time']
        verbose_name = "Period Timing"
        verbose_name_plural = "Period Timings"

    def __str__(self):
        return f"{self.name} ({self.start_time.strftime('%H:%M')} - {self.end_time.strftime('%H:%M')})"


class TeacherSubjectAssignment(models.Model):
    """Maps which teacher teaches which subject for a specific Grade and Division."""
    teacher = models.ForeignKey(User, on_delete=models.CASCADE, related_name='subject_assignments')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='teacher_assignments')
    grade = models.ForeignKey(Grade, on_delete=models.CASCADE, related_name='teacher_assignments')
    division = models.ForeignKey(Division, on_delete=models.CASCADE, null=True, blank=True, related_name='teacher_assignments')
    periods_per_week = models.PositiveIntegerField(default=5, help_text="Target periods per week")
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, null=True, blank=True)

    class Meta:
        unique_together = ['teacher', 'subject', 'grade', 'division']
        verbose_name = "Teacher Subject Assignment"
        verbose_name_plural = "Teacher Subject Assignments"

    def __str__(self):
        div_str = f" ({self.division.name})" if self.division else ""
        return f"{self.teacher.get_full_name() or self.teacher.username} -> {self.subject.name} - {self.grade.name}{div_str}"


class TimetableSlot(models.Model):
    """Stores individual weekly timetable slot assignments for classes."""
    DAY_CHOICES = [
        ('monday', 'Monday'),
        ('tuesday', 'Tuesday'),
        ('wednesday', 'Wednesday'),
        ('thursday', 'Thursday'),
        ('friday', 'Friday'),
        ('saturday', 'Saturday'),
        ('sunday', 'Sunday'),
    ]

    academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, null=True, blank=True)
    grade = models.ForeignKey(Grade, on_delete=models.CASCADE, related_name='timetable_slots')
    division = models.ForeignKey(Division, on_delete=models.CASCADE, null=True, blank=True, related_name='timetable_slots')
    day_of_week = models.CharField(max_length=15, choices=DAY_CHOICES)
    period_timing = models.ForeignKey(PeriodTiming, on_delete=models.CASCADE, related_name='timetable_slots')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='timetable_slots')
    teacher = models.ForeignKey(User, on_delete=models.CASCADE, related_name='timetable_slots')
    room_number = models.CharField(max_length=50, blank=True, null=True, help_text="Classroom or Lab number")
    is_combined = models.BooleanField(default=False, help_text="Is this a joint/combined class period shared across divisions?")
    combined_group_id = models.CharField(max_length=50, blank=True, null=True, help_text="Group tag linking simultaneous combined slots")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ['grade', 'division', 'day_of_week', 'period_timing']
        ordering = ['day_of_week', 'period_timing__period_order']
        verbose_name = "Timetable Slot"
        verbose_name_plural = "Timetable Slots"

    def clean(self):
        from django.core.exceptions import ValidationError
        # 1. Teacher Clash Check
        teacher_clash = TimetableSlot.objects.filter(
            teacher=self.teacher,
            day_of_week=self.day_of_week,
            period_timing=self.period_timing
        ).exclude(pk=self.pk)
        if self.academic_year:
            teacher_clash = teacher_clash.filter(academic_year=self.academic_year)

        if teacher_clash.exists():
            clash = teacher_clash.first()
            # If both slots are marked as combined AND share the same teacher & subject (or combined_group_id), allow joint hall class!
            is_valid_combined = (
                self.is_combined and clash.is_combined and 
                (self.teacher == clash.teacher) and 
                ((self.combined_group_id and self.combined_group_id == clash.combined_group_id) or 
                 (self.subject.name.strip().lower() == clash.subject.name.strip().lower()))
            )
            if not is_valid_combined:
                raise ValidationError(
                    f"Conflict: Teacher {self.teacher.get_full_name() or self.teacher.username} is already assigned to "
                    f"{clash.grade.name} ({clash.division.name if clash.division else 'No Div'}) during {self.period_timing.name} on {self.get_day_of_week_display()}."
                )

        # 2. Class Clash Check
        class_clash = TimetableSlot.objects.filter(
            grade=self.grade,
            division=self.division,
            day_of_week=self.day_of_week,
            period_timing=self.period_timing
        ).exclude(pk=self.pk)
        if self.academic_year:
            class_clash = class_clash.filter(academic_year=self.academic_year)

        if class_clash.exists():
            clash = class_clash.first()
            raise ValidationError(
                f"Conflict: {self.grade.name} ({self.division.name if self.division else 'No Div'}) already has subject "
                f"'{clash.subject.name}' ({clash.teacher.get_full_name() or clash.teacher.username}) during {self.period_timing.name} on {self.get_day_of_week_display()}."
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        div_str = f" {self.division.name}" if self.division else ""
        return f"{self.grade.name}{div_str} | {self.get_day_of_week_display()} {self.period_timing.name}: {self.subject.name} ({self.teacher.get_full_name() or self.teacher.username})"



