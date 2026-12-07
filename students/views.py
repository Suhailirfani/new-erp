from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from .decorators import role_required, student_own_data_required
from django.urls import reverse
from django.contrib import messages
from django.db import models
from django.db.models import Q, Count
from django.utils import timezone
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_POST
from datetime import date, datetime
from django.db.models import Max

try:
    import pandas as pd
    PANDAS_AVAILABLE = True
except ImportError:
    PANDAS_AVAILABLE = False
from .models import (
    Student, Attendance, HostelMovement, Period, Activity, Division, Room,
    ExamType, Subject, MarkEntry, ProgressReport, AcademicYear, Enrollment,
    Grade, Section, Holiday, ExamSubjectMaxMark, NewsTickerItem,
    PeriodTiming, TeacherSubjectAssignment, TimetableSlot,
    HostelActivity, HostelAttendance
)
from .forms import SectionForm, AcademicYearForm, EnquiryForm, GradeForm, DivisionForm, SubjectForm


def get_holiday_dates(start_date, end_date, grade=None):
    """
    Returns a set of date objects that are holidays (Sundays, Second Saturdays,
    and manual holidays from the Holiday model) in the range [start_date, end_date].
    If grade is provided, only includes holidays that apply to that grade (or all grades).
    Respects Holiday entries with is_working_day=True to turn normally non-working days
    (like 2nd Saturdays or Sundays) into official working days.
    """
    from datetime import date, timedelta
    from students.models import Holiday
    from django.db.models import Q
    
    if not start_date or not end_date:
        return set()
        
    holidays_qs = Holiday.objects.filter(date__gte=start_date, date__lte=end_date)
    if grade:
        holidays_qs = holidays_qs.filter(Q(grades__isnull=True) | Q(grades=grade)).distinct()
        
    # Separate holidays into non-working holidays and working day overrides
    non_working_dates = set(holidays_qs.filter(is_working_day=False).values_list('date', flat=True))
    working_override_dates = set(holidays_qs.filter(is_working_day=True).values_list('date', flat=True))
    
    holiday_dates = set(non_working_dates)
    
    curr = start_date
    while curr <= end_date:
        weekday = curr.weekday()
        if weekday == 6:  # Sunday
            holiday_dates.add(curr)
        elif weekday == 5:  # Saturday
            # Second Saturday check (the second Saturday of any month always falls between the 8th and 14th)
            if 8 <= curr.day <= 14:
                holiday_dates.add(curr)
        curr += timedelta(days=1)
        
    # Remove any dates explicitly marked as working days
    holiday_dates = holiday_dates - working_override_dates
    return holiday_dates


def landing_page(request):
    """Public landing page"""
    from .models import LandingPageStats, NewsTickerItem
    from django.db.models import F
    from django.db import OperationalError
    
    # Increment visitor count safely
    try:
        stats, created = LandingPageStats.objects.get_or_create(pk=1)
        if not created:
            LandingPageStats.objects.filter(pk=1).update(visit_count=F('visit_count') + 1)
        else:
            stats.visit_count = 1
            stats.save()
    except OperationalError:
        # Prevent database locked error from crashing page rendering
        pass
        
    active_tickers = NewsTickerItem.objects.filter(is_active=True).order_by('order', '-created_at')
    return render(request, 'students/landing.html', {'active_tickers': active_tickers})


def after_10(request):
    """Public career guide page for students after 10th grade"""
    return render(request, 'students/after_10.html')



def about_us(request):
    """Public About Us page"""
    return render(request, 'students/about_us.html')


def courses_and_fees(request):
    """Public page to view course details and link to calculators"""
    divisions = Division.objects.all().order_by('name')
    context = {
        'divisions': divisions,
        'page_title': 'Courses',
    }
    return render(request, 'students/courses_and_fees.html', context)

def course_fee_calculator(request, course_id):
    """Public page to calculate itemized fees for a specific course"""
    selected_division = get_object_or_404(Division, id=course_id)
    active_year = AcademicYear.objects.filter(is_active=True).first()
    admission_type = request.GET.get('admission_type', 'day_scholar')
    
    fee_breakdown = []
    
    context = {
        'selected_division': selected_division,
        'fee_breakdown': fee_breakdown,
        'admission_type': admission_type,
        'page_title': f'Course Details - {selected_division.name}',
        'active_year': active_year,
    }
    return render(request, 'students/course_fee_calculator.html', context)


def app_brochure_malayalam(request):
    """Render comprehensive Malayalam Feature Brochure for the Web App"""
    return render(request, 'students/web_app_brochure_malayalam.html')


@login_required
def home(request):
    """Dashboard/Home page"""
    context = {}
    
    if request.user.is_authenticated:
        # Ensure profile exists (common for superusers created via CLI)
        if hasattr(request.user, 'profile'):
            profile = request.user.profile
        else:
            profile, created = UserProfile.objects.get_or_create(user=request.user)
            
        today = date.today()
        today_holiday = Holiday.objects.filter(date=today).first()
        context['today_holiday'] = today_holiday
        active_year = AcademicYear.objects.filter(is_active=True).first()
        context['active_year'] = active_year
        
        # Only calculate administrative statistics if the user is not a student
        if profile.role != 'student':
            # Statistics
            total_students = Student.objects.filter(is_active=True).count()
            hostel_students = Student.objects.filter(student_type='hostel', is_active=True).count()
            day_scholar_students = Student.objects.filter(student_type='day_scholar', is_active=True).count()
    
            # Today's attendance stats
            today_attendance = Attendance.objects.filter(date=today)
            today_present = today_attendance.filter(status='present').count()
            today_absent = today_attendance.filter(status='absent').count()
    
            # Pending hostel movements (not returned)
            pending_movements = HostelMovement.objects.filter(is_returned=False).count()
            
            # Total Exams count
            total_exams = ExamType.objects.count()
            
            # Landing page visitor count
            from .models import LandingPageStats
            stats, _ = LandingPageStats.objects.get_or_create(pk=1)
            visitor_count = stats.visit_count
    
            context.update({
                'total_students': total_students,
                'hostel_students': hostel_students,
                'day_scholar_students': day_scholar_students,
                'today_present': today_present,
                'today_absent': today_absent,
                'pending_movements': pending_movements,
                'visitor_count': visitor_count,
                'total_exams': total_exams,
            })
            
        elif profile.role == 'student' and profile.student_record:
            # Student-only Portal Data
            student = profile.student_record
            st_grade = student.grade
            if st_grade:
                today_holiday = Holiday.objects.filter(date=today).filter(Q(grades__isnull=True) | Q(grades=st_grade)).first()
            else:
                today_holiday = Holiday.objects.filter(date=today).filter(grades__isnull=True).first()
            context['today_holiday'] = today_holiday
            
            # 1. Attendance Data
            student_today_att = Attendance.objects.filter(student=student, date=today).first()
            today_status = student_today_att.status if student_today_att else 'not_marked'

            # Determine effective session start date for this student's class
            enrollment = student.enrollments.filter(academic_year=context.get('active_year')).first()
            grade_obj = enrollment.grade if enrollment else st_grade
            if grade_obj and grade_obj.session_start_date:
                session_start = grade_obj.session_start_date
            elif context.get('active_year') and context['active_year'].start_date:
                session_start = context['active_year'].start_date
            else:
                session_start = None
            context['session_start'] = session_start
            
            # Monthly attendance
            import calendar
            try:
                current_month = int(request.GET.get('month', today.month))
                curr_year = int(request.GET.get('year', today.year))
                if not (1 <= current_month <= 12):
                    current_month = today.month
                if not (1900 <= curr_year <= 2100):
                    curr_year = today.year
            except (ValueError, TypeError):
                current_month = today.month
                curr_year = today.year

            monthly_att = Attendance.objects.filter(
                student=student, 
                date__year=curr_year, 
                date__month=current_month
            )
            m_start = date(curr_year, current_month, 1)
            m_end = date(curr_year, current_month, calendar.monthrange(curr_year, current_month)[1])
            m_holidays = get_holiday_dates(m_start, m_end)
            
            monthly_att_stats = monthly_att.exclude(date__in=m_holidays, status='absent')
            monthly_total = monthly_att_stats.count()
            monthly_present = monthly_att_stats.filter(status='present').count()
            monthly_attended = monthly_att_stats.filter(status__in=['present', 'late', 'excused']).count()
            attendance_monthly_percentage = round((monthly_attended / monthly_total * 100), 2) if monthly_total > 0 else 0
            current_month_name = date(curr_year, current_month, 1).strftime('%B %Y')

            # Dropdown choices
            months_choices = [(i, calendar.month_name[i]) for i in range(1, 13)]
            years_choices = list(range(today.year - 2, today.year + 2))
            
            # Yearly attendance - always from session start
            if session_start:
                yearly_att = Attendance.objects.filter(
                    student=student,
                    date__gte=session_start,
                    date__lte=active_year.end_date if active_year and active_year.end_date else today
                )
                y_end = active_year.end_date if active_year and active_year.end_date else today
                y_holidays = get_holiday_dates(session_start, y_end)
                
                yearly_att_stats = yearly_att.exclude(date__in=y_holidays, status='absent')
                yearly_total = yearly_att_stats.count()
                yearly_present = yearly_att_stats.filter(status='present').count()
                
                yearly_attended = yearly_att_stats.filter(status__in=['present', 'late', 'excused']).count()
                attendance_yearly_percentage = round((yearly_attended / yearly_total * 100), 2) if yearly_total > 0 else 0
            else:
                yearly_total = 0
                yearly_present = 0
                attendance_yearly_percentage = 0
                
            # 2. Results / Academics Data
            # All results in the active academic year
            from collections import OrderedDict
            exam_results = []
            exams_with_results = []
            performance_data = []

            # Build query filter for student mark entries
            mark_entries_filter = Q(student=student)
            if active_year:
                mark_entries_filter &= (Q(enrollment__academic_year=active_year) | Q(enrollment__isnull=True))

            # Query published mark entries (or all mark entries if none published)
            exam_results_qs = MarkEntry.objects.filter(
                mark_entries_filter,
                exam_type__is_published=True
            ).select_related('exam_type', 'subject').order_by('exam_type__order', 'exam_type__id', 'subject__subject_type', 'subject__name')
            
            if not exam_results_qs.exists():
                exam_results_qs = MarkEntry.objects.filter(
                    mark_entries_filter
                ).select_related('exam_type', 'subject').order_by('exam_type__order', 'exam_type__id', 'subject__subject_type', 'subject__name')

            overrides_map = {
                (esm.exam_type_id, esm.subject_id): esm.max_marks
                for esm in ExamSubjectMaxMark.objects.all()
            }
            overrides_pass = {
                (esm.exam_type_id, esm.subject_id): esm.pass_marks
                for esm in ExamSubjectMaxMark.objects.filter(pass_marks__isnull=False)
            }
            
            exams_map = OrderedDict()
            for r in exam_results_qs:
                ov = overrides_map.get((r.exam_type_id, r.subject_id))
                if ov is not None and ov > 0:
                    r.max_marks = ov
                elif r.subject and r.subject.max_marks:
                    r.max_marks = r.subject.max_marks

                ov_p = overrides_pass.get((r.exam_type_id, r.subject_id))
                if ov_p is not None and ov_p >= 0:
                    r.pass_marks = ov_p
                elif r.subject and r.subject.pass_marks is not None:
                    r.pass_marks = r.subject.pass_marks

                exam_results.append(r)
                if r.exam_type not in exams_map:
                    exams_map[r.exam_type] = []
                exams_map[r.exam_type].append(r)

            # Build structured exam list for expandable accordion and trend chart
            exam_idx = 0
            for exam_obj, entries in exams_map.items():
                total_obtained = sum(e.marks_obtained for e in entries if not e.is_absent)
                total_max = sum(e.max_marks for e in entries)
                pct = round((float(total_obtained) / float(total_max) * 100), 1) if total_max > 0 else 0
                has_failed = any(not e.is_passed for e in entries)

                if has_failed:
                    overall_grade = 'F'
                    overall_status = 'FAILED'
                else:
                    if pct >= 90:
                        overall_grade = 'A+'
                    elif pct >= 80:
                        overall_grade = 'A'
                    elif pct >= 70:
                        overall_grade = 'B+'
                    elif pct >= 60:
                        overall_grade = 'B'
                    elif pct >= 50:
                        overall_grade = 'C+'
                    elif pct >= 40:
                        overall_grade = 'C'
                    else:
                        overall_grade = 'F'
                    overall_status = 'PASSED'

                # Check if ProgressReport exists for official rank / percentage
                rep = ProgressReport.objects.filter(student=student, exam_type=exam_obj).first()
                chart_pct = float(rep.overall_percentage) if (rep and rep.overall_percentage) else float(pct)
                rank = rep.rank if rep else None

                exams_with_results.append({
                    'exam': exam_obj,
                    'entries': entries,
                    'total_obtained': total_obtained,
                    'total_max': total_max,
                    'percentage': pct,
                    'overall_grade': overall_grade,
                    'overall_status': overall_status,
                    'has_failed': has_failed,
                    'rank': rank,
                    'subject_count': len(entries),
                    'is_first': (exam_idx == 0)
                })

                performance_data.append({
                    'exam': exam_obj.name,
                    'percentage': chart_pct
                })
                exam_idx += 1

            # Fallback for trend chart if performance_data is still empty: query ProgressReport directly
            if not performance_data and active_year:
                progress_reports = ProgressReport.objects.filter(
                    student=student,
                    enrollment__academic_year=active_year
                ).select_related('exam_type').order_by('generated_at')
                for rep in progress_reports:
                    performance_data.append({
                        'exam': rep.exam_type.name,
                        'percentage': float(rep.overall_percentage)
                    })

            import json
            performance_data_json = json.dumps(performance_data)
            
            # 3. Hostel Movement Data
            hostel_status = None
            if student.student_type == 'hostel':
                # Check for an open 'Away' record
                open_movement = HostelMovement.objects.filter(student=student, is_returned=False).first()
                hostel_status = 'away' if open_movement else 'present'

            # 4. Fee & Dues Summary Data for Student
            from decimal import Decimal
            pending_fee_amount = Decimal('0.00')
            total_fee_billed = Decimal('0.00')
            total_fee_paid = Decimal('0.00')
            total_fee_concessions = Decimal('0.00')
            pending_fee_count = 0
            has_pending_fees = False

            try:
                from fees.services import sync_student_monthly_dues
                sync_student_monthly_dues(student)
                
                st_fees = student.fees.all()
                for sf in st_fees:
                    total_fee_billed += sf.total_amount
                    total_fee_concessions += sf.concession_amount
                    total_fee_paid += sf.amount_paid
                    if sf.balance > 0:
                        pending_fee_amount += sf.balance
                        pending_fee_count += 1
                has_pending_fees = (pending_fee_amount > 0)
            except Exception:
                pass
                
            context.update({
                'student_record': student,
                'today_status': today_status,
                'monthly_total': monthly_total,
                'monthly_present': monthly_present,
                'attendance_monthly_percentage': attendance_monthly_percentage,
                'current_month_name': current_month_name,
                'selected_month': current_month,
                'selected_year': curr_year,
                'months_choices': months_choices,
                'years_choices': years_choices,
                'yearly_total': yearly_total,
                'yearly_present': yearly_present,
                'attendance_yearly_percentage': attendance_yearly_percentage,
                'exam_results': exam_results,
                'exams_with_results': exams_with_results,
                'performance_data_json': performance_data_json,
                'hostel_status': hostel_status,
                'pending_fee_amount': pending_fee_amount,
                'has_pending_fees': has_pending_fees,
                'pending_fee_count': pending_fee_count,
                'total_fee_billed': total_fee_billed,
                'total_fee_paid': total_fee_paid,
                'total_fee_concessions': total_fee_concessions,
            })
        
    return render(request, 'students/home.html', context)


@role_required(['admin', 'teacher', 'accountant'])
def student_create(request):
    """Create a new student"""
    academic_years = AcademicYear.objects.all().order_by('-start_date')
    active_year = AcademicYear.objects.filter(is_active=True).first()
    
    if request.method == 'POST':
        student_id = request.POST.get('student_id')
        first_name = request.POST.get('first_name')
        last_name = request.POST.get('last_name')
        grade_id = request.POST.get('grade')
        division_id = request.POST.get('division') or None
        room_id = request.POST.get('room') or None
        
        section_id = request.POST.get('section') or None
        if grade_id:
            grade_obj = Grade.objects.filter(id=grade_id).first()
            if grade_obj and grade_obj.section:
                section_id = grade_obj.section.id

        student_type = request.POST.get('student_type', 'day_scholar')
        email = request.POST.get('email', '')
        phone = request.POST.get('phone', '')
        address = request.POST.get('address', '')
        bus_stop_id = request.POST.get('bus_stop') if student_type == 'day_scholar' else None
        
        form_year_id = request.POST.get('academic_year_id')
        form_year = None
        if form_year_id:
            form_year = AcademicYear.objects.filter(id=form_year_id).first()
        else:
            form_year = active_year

        # Check if student_id already exists
        if Student.objects.filter(student_id=student_id).exists():
            messages.error(request, f'Student with ID {student_id} already exists.')
        else:
            student = Student.objects.create(
                student_id=student_id,
                first_name=first_name,
                last_name=last_name,
                student_type=student_type,
                email=email,
                phone=phone,
                address=address,
                bus_stop_id=bus_stop_id,
            )
            
            siblings_ids = request.POST.getlist('siblings')
            if siblings_ids:
                student.siblings.set(siblings_ids)
            
            if form_year:
                Enrollment.objects.create(
                    student=student,
                    academic_year=form_year,
                    section_id=section_id if section_id else None,
                    grade_id=grade_id,
                    division_id=division_id if division_id else None,
                    room_id=room_id if room_id else None
                )
            
            messages.success(request, f'Student {student.full_name} created successfully for {form_year.name if form_year else "the selected year"}!')
            return redirect('students:student_list')

    divisions = Division.objects.all()
    rooms = Room.objects.all()
    sections = Section.objects.all().order_by('order', 'name')
    grades = Grade.objects.all().order_by('order', 'name')
    all_students = Student.objects.filter(is_active=True).order_by('first_name', 'last_name')
    from fees.models import BusStop
    bus_stops = BusStop.objects.all().order_by('stop_name')
    context = {
        'all_students': all_students,
        'divisions': divisions,
        'rooms': rooms,
        'sections': sections,
        'grades': grades,
        'academic_years': academic_years,
        'active_year': active_year,
        'bus_stops': bus_stops,
    }
    return render(request, 'students/student_create.html', context)


@role_required(['admin', 'accountant'])
def student_bulk_import(request):
    """Bulk import students from Excel file"""
    if not PANDAS_AVAILABLE:
        messages.error(request, 'pandas library is required for bulk import. Please install it: pip install pandas openpyxl')
        return redirect('students:student_list')

    academic_years = AcademicYear.objects.all().order_by('-start_date')
    active_year = AcademicYear.objects.filter(is_active=True).first()

    if request.method == 'POST':
        if 'excel_file' not in request.FILES:
            messages.error(request, 'Please select an Excel file.')
            return redirect('students:student_bulk_import')

        excel_file = request.FILES['excel_file']
        
        form_year_id = request.POST.get('academic_year_id')
        form_year = None
        if form_year_id:
            form_year = AcademicYear.objects.filter(id=form_year_id).first()
        else:
            form_year = active_year
            
        if not form_year:
            messages.error(request, 'No academic year selected or active.')
            return redirect('students:student_bulk_import')

        try:
            # Read Excel file
            df = pd.read_excel(excel_file)

            # Expected columns (case-insensitive matching)
            required_columns = ['student_id', 'first_name', 'last_name', 'grade']
            optional_columns = ['division', 'room', 'student_type', 'email', 'phone', 'address', 'section']

            # Normalize column names (lowercase and strip spaces)
            df.columns = df.columns.str.lower().str.strip()

            # Check required columns
            missing_columns = [col for col in required_columns if col not in df.columns]
            if missing_columns:
                messages.error(request, f'Missing required columns: {", ".join(missing_columns)}')
                return redirect('students:student_bulk_import')

            # Get divisions, rooms, and grades for lookup
            divisions = {div.name.lower(): div for div in Division.objects.all()}
            rooms = {room.room_number.lower(): room for room in Room.objects.all()}
            grades = {g.name.lower(): g for g in Grade.objects.all()}

            success_count = 0
            error_count = 0
            errors = []

            # Process each row
            for index, row in df.iterrows():
                try:
                    student_id = str(row['student_id']).strip()
                    first_name = str(row['first_name']).strip()
                    last_name = str(row['last_name']).strip()
                    grade = str(row['grade']).strip()

                    # Check if student already exists
                    if Student.objects.filter(student_id=student_id).exists():
                        errors.append(f"Row {index + 2}: Student ID {student_id} already exists")
                        error_count += 1
                        continue

                    # Validate grade is not empty
                    if not grade or grade == 'nan':
                        errors.append(f"Row {index + 2}: Grade cannot be empty")
                        error_count += 1
                        continue

                    # Get grade object
                    grade_obj = grades.get(grade.lower())
                    if not grade_obj:
                        errors.append(f"Row {index + 2}: Grade '{grade}' does not exist")
                        error_count += 1
                        continue

                    # Get division
                    division = None
                    if 'division' in df.columns and pd.notna(row.get('division')):
                        div_name = str(row['division']).strip().lower()
                        division = divisions.get(div_name)
                        if not division:
                            # Try to find by case-insensitive match
                            for div in Division.objects.all():
                                if div.name.lower() == div_name:
                                    division = div
                                    break

                    # Get room
                    room = None
                    if 'room' in df.columns and pd.notna(row.get('room')):
                        room_number = str(row['room']).strip().lower()
                        room = rooms.get(room_number)
                        if not room:
                            # Try to find by case-insensitive match
                            for r in Room.objects.all():
                                if r.room_number.lower() == room_number:
                                    room = r
                                    break

                    # Get section
                    section = None
                    if 'section' in df.columns and pd.notna(row.get('section')):
                        section_name = str(row['section']).strip().lower()
                        for s in Section.objects.all():
                            if s.name.lower() == section_name:
                                section = s
                                break

                    # Get student type
                    student_type = 'day_scholar'
                    if 'student_type' in df.columns and pd.notna(row.get('student_type')):
                        st_type = str(row['student_type']).strip().lower()
                        if st_type in ['hostel', 'day_scholar', 'day scholar']:
                            student_type = 'hostel' if st_type == 'hostel' else 'day_scholar'

                    # Get optional fields
                    email = str(row.get('email', '')).strip() if 'email' in df.columns and pd.notna(row.get('email')) else ''
                    
                    phone = str(row.get('phone', '')).strip() if 'phone' in df.columns and pd.notna(row.get('phone')) else ''
                    if phone.endswith('.0'):
                        phone = phone[:-2]
                        
                    address = str(row.get('address', '')).strip() if 'address' in df.columns and pd.notna(row.get('address')) else ''

                    # Create student
                    student = Student.objects.create(
                        student_id=student_id,
                        first_name=first_name,
                        last_name=last_name,
                        student_type=student_type,
                        email=email,
                        phone=phone,
                        address=address,
                    )
                    
                    Enrollment.objects.create(
                        student=student,
                        academic_year=form_year,
                        grade=grade_obj, # Use Grade object
                        section=section,
                        division=division,
                        room=room
                    )
                    
                    success_count += 1

                except Exception as e:
                    errors.append(f"Row {index + 2}: {str(e)}")
                    error_count += 1

            # Show results
            if success_count > 0:
                messages.success(request, f'Successfully imported {success_count} student(s) into {form_year.name}.')
            if error_count > 0:
                error_msg = f'Failed to import {error_count} student(s).'
                if errors:
                    error_msg += f' Errors: {"; ".join(errors[:5])}'  # Show first 5 errors
                    if len(errors) > 5:
                        error_msg += f' ... and {len(errors) - 5} more.'
                messages.warning(request, error_msg)

            return redirect('students:student_list')

        except Exception as e:
            messages.error(request, f'Error reading Excel file: {str(e)}')
            return redirect('students:student_bulk_import')

    # GET request - show upload form
    context = {
        'academic_years': academic_years,
        'active_year': active_year,
        'sample_columns': [
            'student_id (Required)',
            'first_name (Required)',
            'last_name (Required)',
            'grade (Required)',
            'division (Optional)',
            'room (Optional)',
            'section (Optional)',
            'student_type (Optional: day_scholar or hostel)',
            'email (Optional)',
            'phone (Optional)',
            'address (Optional)'
        ]
    }
    return render(request, 'students/student_bulk_import.html', context)


@role_required(['admin', 'accountant'])
def student_bulk_import_template(request):
    """Download an Excel template for bulk student import"""
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Students Import Template"

    columns = [
        ("student_id", True, "STU001", 15),
        ("first_name", True, "John", 20),
        ("last_name", True, "Doe", 20),
        ("grade", True, "10", 10),
        ("division", False, "A", 15),
        ("room", False, "101", 10),
        ("section", False, "HS", 10),
        ("student_type", False, "day_scholar", 15),
        ("email", False, "john@example.com", 25),
        ("phone", False, "1234567890", 15),
        ("address", False, "123 Main St", 30),
    ]

    # Writing headers and initial data
    for col_idx, (col_name, is_required, sample_val, width) in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=col_idx, value=col_name)
        # Header Style
        cell.font = Font(bold=True, color="FFFFFF")
        fill_color = "007BFF" if is_required else "6C757D" # Blue for required, grey for optional
        cell.fill = PatternFill(start_color=fill_color, end_color=fill_color, fill_type="solid")
        
        # Adjust width
        ws.column_dimensions[get_column_letter(col_idx)].width = width
        
        # Add sample data
        ws.cell(row=2, column=col_idx, value=sample_val)

    # Prepare HttpResponse
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="student_import_template.xlsx"'
    wb.save(response)
    
    return response

@role_required(['admin', 'accountant'])
def student_upgrade(request):
    """Upgrade students to next grade (e.g., grade 11 to 12, or 1st Year to 2nd Year)"""
    active_year = AcademicYear.objects.filter(is_active=True).first()
    if not active_year:
        messages.error(request, 'Please set an active academic year to perform upgrades.')
        return redirect('students:home')

    if request.method == 'POST':
        from_grade_name = request.POST.get('from_grade', '').strip()
        to_grade_name = request.POST.get('to_grade', '').strip()
        confirm = request.POST.get('confirm')

        if not from_grade_name or not to_grade_name:
            messages.error(request, 'Please enter both from and to grades.')
            return redirect('students:student_upgrade')

        if from_grade_name == to_grade_name:
            messages.error(request, 'From grade and to grade cannot be the same.')
            return redirect('students:student_upgrade')

        # Get Grade objects
        from_grade_obj = get_object_or_404(Grade, name=from_grade_name)
        to_grade_obj, _ = Grade.objects.get_or_create(name=to_grade_name)

        # Find latest enrollment for each active student
        enrollments_to_upgrade = []
        active_students = Student.objects.filter(is_active=True).prefetch_related('enrollments__academic_year')
        
        for student in active_students:
            # Order by academic year name descending to get latest
            enrollments = sorted(student.enrollments.all(), key=lambda x: x.academic_year.name, reverse=True)
            if enrollments:
                latest = enrollments[0]
                if latest.grade == from_grade_obj: # Compare with Grade object
                    # Also check if they already have an enrollment in the active year that is NOT from_grade
                    active_yr_enrollment = next((e for e in enrollments if e.academic_year == active_year), None)
                    if not active_yr_enrollment or active_yr_enrollment.grade == from_grade_obj: # Compare with Grade object
                        enrollments_to_upgrade.append(latest)

        count = len(enrollments_to_upgrade)

        if count == 0:
            messages.warning(request, f'No active students found in grade "{from_grade_name}" to upgrade.')
            return redirect('students:student_upgrade')

        if confirm != 'yes':
            # Show confirmation page
            context = {
                'from_grade': from_grade_name,
                'to_grade': to_grade_name,
                'student_count': count,
                'enrollments': enrollments_to_upgrade[:50],  # Show first 50 for preview
                'show_all': count > 50,
            }
            return render(request, 'students/student_upgrade_confirm.html', context)

        # Perform upgrade
        updated_count = 0
        created_count = 0
        for latest in enrollments_to_upgrade:
            # If the latest enrollment is ALREADY in the active year, we update it
            if latest.academic_year == active_year:
                latest.grade = to_grade_obj # Update with Grade object
                latest.save()
                updated_count += 1
            else:
                # Create a new enrollment for the active year
                Enrollment.objects.create(
                    student=latest.student,
                    academic_year=active_year,
                    grade=to_grade_obj, # Use Grade object
                    division=latest.division,
                    room=latest.room,
                    section=latest.section
                )
                created_count += 1

        messages.success(request, f'Successfully upgraded {updated_count + created_count} student(s) from grade "{from_grade_name}" to grade "{to_grade_name}".')
        return redirect('students:student_list')

    # GET request - show upgrade form
    # Get all existing grades from database
    existing_grades = Grade.objects.all().order_by('order', 'name') # Fetch Grade objects
    context = {
        'existing_grades': existing_grades,
    }
    return render(request, 'students/student_upgrade.html', context)


@role_required(['admin', 'accountant'])
def student_graduate(request):
    """Graduate students to Alumni (e.g., from Grade 12 or Final Year)"""
    active_year = AcademicYear.objects.filter(is_active=True).first()
    if not active_year:
        messages.error(request, 'Please set an active academic year to perform graduations.')
        return redirect('students:home')

    if request.method == 'POST':
        from_grade_name = request.POST.get('from_grade', '').strip()
        confirm = request.POST.get('confirm')

        if not from_grade_name:
            messages.error(request, 'Please select a grade to graduate.')
            return redirect('students:student_graduate')

        from_grade_obj = get_object_or_404(Grade, name=from_grade_name)

        # Find latest enrollment for each active student
        enrollments_to_graduate = []
        active_students = Student.objects.filter(is_active=True).prefetch_related('enrollments__academic_year')
        
        for student in active_students:
            # Order by academic year name descending to get latest
            enrollments = sorted(student.enrollments.all(), key=lambda x: x.academic_year.name, reverse=True)
            if enrollments:
                latest = enrollments[0]
                if latest.grade == from_grade_obj: # Compare with Grade object
                    # Only graduate if their latest enrollment is in the active year and matches from_grade
                    if latest.academic_year == active_year:
                        enrollments_to_graduate.append(latest)

        count = len(enrollments_to_graduate)

        if count == 0:
            messages.warning(request, f'No active students found in grade "{from_grade_name}" for the current academic year to graduate.')
            return redirect('students:student_graduate')

        if confirm != 'yes':
            # Show confirmation page
            context = {
                'from_grade': from_grade_name,
                'student_count': count,
                'enrollments': enrollments_to_graduate[:50],  # Show first 50 for preview
                'show_all': count > 50,
            }
            return render(request, 'students/student_graduate_confirm.html', context)

        # Perform graduation
        from alumni.models import AlumniRegistration

        graduated_count = 0
        for latest in enrollments_to_graduate:
            student = latest.student
            
            # Create Alumni record
            AlumniRegistration.objects.create(
                name=student.full_name,
                course=latest.division,
                batch=active_year.name,
                mobile_no=student.phone or ''
            )
            
            # Deactivate student
            student.is_active = False
            student.save()
            
            graduated_count += 1

        messages.success(request, f'Successfully graduated {graduated_count} student(s) from grade "{from_grade_name}" to Alumni.')
        return redirect('students:student_list')

    # GET request - show graduate form
    existing_grades = Grade.objects.all().order_by('order', 'name') # Fetch Grade objects
    context = {
        'existing_grades': existing_grades,
    }
    return render(request, 'students/student_graduate.html', context)


@role_required(['admin', 'teacher', 'accountant', 'ntstaff'])
def student_list(request):
    """List all students for the active academic year with filters"""
    if hasattr(request.user, 'profile') and request.user.profile.role == 'student':
        messages.error(request, "Access denied. Students are not allowed to view the student directory.")
        return redirect('students:home')
        
    active_year = AcademicYear.objects.filter(is_active=True).first()
    
    if not active_year:
        messages.warning(request, "Please create and set an Active Academic Year first.")
        # Fallback to just basic student list if no academic year exists
        students = Student.objects.filter(is_active=True)
    else:
        # We query Enrollments for the active year
        enrollments = Enrollment.objects.filter(academic_year=active_year, student__is_active=True).select_related('student', 'division', 'room', 'grade')

        # Filters
        grade_id = request.GET.get('grade') # Get grade ID
        division = request.GET.get('division')
        section = request.GET.get('section')
        student_type = request.GET.get('student_type')
        room = request.GET.get('room')
        search = request.GET.get('search')

        if grade_id:
            enrollments = enrollments.filter(grade_id=grade_id) # Filter by grade ID
        if division:
            enrollments = enrollments.filter(division_id=division)
        if section:
            enrollments = enrollments.filter(section_id=section)
        if student_type:
            enrollments = enrollments.filter(student__student_type=student_type)
        if room:
            enrollments = enrollments.filter(room_id=room)
        if search:
            enrollments = enrollments.filter(
                Q(student__student_id__icontains=search) |
                Q(student__first_name__icontains=search) |
                Q(student__last_name__icontains=search)
            )
        
        # Apply ordering: Grade (order then name), Division name, then Student ID
        enrollments = enrollments.order_by(
            'grade__order', 
            'grade__name', 
            'division__name', 
            'student__student_id'
        )
        
        # We will pass enrollments instead of students to the template, but we will adapt the template or rename the variable. 
        # Let's pass 'enrollments' as 'students' variable to MINIMIZE template changes initially,
        # but wait, the template expects `student.student_id`, `student.full_name`, `student.grade`. 
        # An enrollment has `enrollment.student.student_id`, `enrollment.grade`.
        # So we MUST update the template anyway to use `enrollment` objects. Let's pass 'enrollments'.
        
        students = enrollments 

    if request.GET.get('export') == 'excel':
        import openpyxl
        from django.http import HttpResponse
        
        response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition'] = 'attachment; filename="students_list.xlsx"'
        
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Students List"
        
        columns = ['Student ID', 'Full Name', 'Grade', 'Division', 'Room', 'Student Type', 'Phone', 'Email', 'Address']
        ws.append(columns)
        
        for item in students:
            if hasattr(item, 'student'): # Enrollment
                s = item.student
                grade_val = item.grade.name if item.grade else '' # Access grade name
                div_val = item.division.name if item.division else ''
                room_val = item.room.room_number if item.room else ''
            else: # Student fallback if no active year
                s = item
                grade_val = ''
                div_val = ''
                room_val = ''
                
            ws.append([
                s.student_id,
                s.full_name,
                grade_val,
                div_val,
                room_val,
                s.get_student_type_display(),
                s.phone,
                s.email,
                s.address
            ])
            
        wb.save(response)
        return response

    if grade_id:
        divisions = Division.objects.filter(grade_id=grade_id).order_by('name')
    else:
        divisions = Division.objects.none()
    rooms = Room.objects.all()
    sections = Section.objects.all().order_by('order', 'name')
    grades = Grade.objects.all().order_by('order', 'name') # Fetch Grade objects

    context = {
        'students': students,
        'divisions': divisions,
        'rooms': rooms,
        'sections': sections,
        'grades': grades, # Pass Grade objects
        'current_filters': {
            'grade': grade_id if active_year else None, # Use grade_id
            'division': division if active_year else None,
            'section': section if active_year else None,
            'student_type': student_type if active_year else None,
            'room': room if active_year else None,
            'search': search if active_year else None,
        }
    }
    
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return render(request, 'students/partials/student_table_body.html', context)
        
    return render(request, 'students/student_list.html', context)


@role_required(['admin', 'teacher'])
def mark_attendance(request):
    """Mark attendance - Step 1: Select Date and Class"""
    attendance_type = request.GET.get('type', 'daily')
    selected_date = request.GET.get('date', date.today().isoformat())
    period_id = request.GET.get('period')
    activity_id = request.GET.get('activity')
    
    # -------------------------------------------------
    # CLASSROOM-WISE SUMMARY (GRADE + DIVISION)
    # -------------------------------------------------
    classroom_summary = OrderedDict()
    
    active_year = AcademicYear.objects.filter(is_active=True).first()
    if not active_year:
        messages.error(request, 'Please set an active academic year to mark attendance.')
        return redirect('students:home')
    
    # Get all active classes
    active_enrollments = Enrollment.objects.filter(
        academic_year=active_year, 
        student__is_active=True,
        grade__isnull=False
    ).values(
        'grade__section__id', 'grade__section__name', 
        'grade__id', 'grade__name', 
        'division__id', 'division__name'
    ).distinct()
    
    for cls in active_enrollments:
        if not cls['grade__id']: # Skip students without a grade
            continue
        g_id = cls['grade__id']
        g_name = cls['grade__name']
        d_id = cls['division__id']
        d_name = cls['division__name'] or 'No Division'
        s_id = cls['grade__section__id']
        s_name = cls['grade__section__name'] or 'No Section'
        cls_name = f"{g_name} - {d_name}"
        
        # Get count of students in this class
        student_count = Enrollment.objects.filter(academic_year=active_year, student__is_active=True, grade_id=g_id)
        if d_id:
            student_count = student_count.filter(division_id=d_id)
        else:
            student_count = student_count.filter(division__isnull=True)
            
        student_count = student_count.count()
        if student_count == 0:
            continue
            
        # Get count of recorded attendance for this class on selected date/type
        recorded_query = Attendance.objects.filter(
            date=selected_date,
            attendance_type=attendance_type,
            enrollment__grade_id=g_id,
            enrollment__academic_year=active_year
        )
        if d_id:
            recorded_query = recorded_query.filter(enrollment__division_id=d_id)
        else:
            recorded_query = recorded_query.filter(enrollment__division__isnull=True)
            
        if attendance_type == 'period' and period_id:
            recorded_query = recorded_query.filter(period_id=period_id)
        elif attendance_type == 'activity' and activity_id:
            recorded_query = recorded_query.filter(activity_id=activity_id)

        recorded_count = recorded_query.count()
        
        # Build status string (e.g., "12 / 12 Marked" or "0 / 12 Marked")
        if recorded_count == student_count:
            status = 'Complete'
            status_class = 'success'
        elif recorded_count > 0:
            status = 'Partial'
            status_class = 'warning'
        else:
            status = 'Not Marked'
            status_class = 'danger'
            
        classroom_summary[cls_name] = {
            'section_id': s_id,
            'section': s_name,
            'grade_id': g_id, # Pass grade ID
            'grade_name': g_name, # Pass grade name
            'division_id': d_id,
            'division': d_name,
            'student_count': student_count,
            'recorded_count': recorded_count,
            'status': status,
            'status_class': status_class
        }

    # Sorting
    division_summary = {k: v for k, v in classroom_summary.items() if v['division'] != 'No Division'}

    periods = Period.objects.all()
    activities = Activity.objects.filter(date=selected_date) if selected_date else Activity.objects.none()

    context = {
        'attendance_type': attendance_type,
        'selected_date': selected_date,
        'periods': periods,
        'activities': activities,
        'selected_period': period_id,
        'selected_activity': activity_id,
        'classroom_summary': classroom_summary,
        'division_summary': division_summary,
    }
    return render(request, 'students/mark_attendance.html', context)

@role_required(['admin', 'teacher'])
def mark_attendance_class(request, grade_id, division_id): # Changed grade to grade_id
    """Mark attendance - Step 2: Enter attendance for specific class"""
    attendance_type = request.GET.get('type', 'daily')
    selected_date = request.GET.get('date', date.today().isoformat())
    period_id = request.GET.get('period')
    activity_id = request.GET.get('activity')
    section_id = request.GET.get('section')
    
    # Handle division matching 'None' (from URL)
    actual_division_id = None if division_id == 0 else division_id
    
    active_year = AcademicYear.objects.filter(is_active=True).first()
    if not active_year:
        messages.error(request, 'Please set an active academic year to mark attendance.')
        return redirect('students:home')

    grade_obj = get_object_or_404(Grade, id=grade_id) # Get Grade object

    # Get enrollments based on class
    enrollments = Enrollment.objects.filter(academic_year=active_year, student__is_active=True, grade=grade_obj).select_related('student', 'division', 'room', 'section')
    
    if grade_obj.section:
        section_name = grade_obj.section.name
    else:
        section_name = "No Section"
        
    if actual_division_id:
        enrollments = enrollments.filter(division_id=actual_division_id)
        division = get_object_or_404(Division, id=actual_division_id)
        class_name = f"{section_name} - {grade_obj.name} - {division.name}" 
    else:
        enrollments = enrollments.filter(division__isnull=True)
        class_name = f"{section_name} - {grade_obj.name} - No Division"

    # Get existing attendance for the date
    existing_attendance = {}
    if attendance_type == 'period' and period_id:
        existing_attendance = {
            att.enrollment_id: att.status
            for att in Attendance.objects.filter(
                date=selected_date,
                attendance_type='period',
                period_id=period_id,
                enrollment__in=enrollments
            )
        }
    elif attendance_type == 'activity' and activity_id:
        existing_attendance = {
            att.enrollment_id: att.status
            for att in Attendance.objects.filter(
                date=selected_date,
                attendance_type='activity',
                activity_id=activity_id,
                enrollment__in=enrollments
            )
        }
    elif attendance_type == 'daily':
        existing_attendance = {
            att.enrollment_id: att.status
            for att in Attendance.objects.filter(
                date=selected_date,
                attendance_type='daily',
                enrollment__in=enrollments
            )
        }

    if request.method == 'POST':
        # Automatically determine who is marking the attendance from the logged-in user
        marked_by = request.user.get_full_name() or request.user.username
        if not marked_by:
            marked_by = "Admin" # Fallback if user somehow has no name/username
            
        attendance_data = request.POST.getlist('attendance')
        success_count = 0

        for data in attendance_data:
            enrollment_id, status = data.split('|')
            enrollment = get_object_or_404(Enrollment, id=enrollment_id)
            student = enrollment.student

            # Build filter for finding existing attendance
            filter_kwargs = {
                'student': student,
                'enrollment': enrollment,
                'date': selected_date,
                'attendance_type': attendance_type,
            }

            if attendance_type == 'period':
                if period_id:
                    filter_kwargs['period_id'] = period_id
                else:
                    continue  # Skip if period is required but not provided
            elif attendance_type == 'activity':
                if activity_id:
                    filter_kwargs['activity_id'] = activity_id
                else:
                    continue  # Skip if activity is required but not provided
            else:  # daily
                filter_kwargs['period__isnull'] = True
                filter_kwargs['activity__isnull'] = True

            attendance, created = Attendance.objects.update_or_create(
                defaults={
                    'status': status,
                    'marked_by': marked_by,
                },
                **filter_kwargs
            )
            success_count += 1

        params = [f"type={attendance_type}", f"date={selected_date}"]
        if period_id: params.append(f"period={period_id}")
        if activity_id: params.append(f"activity={activity_id}")
        
        return redirect(f"{reverse('students:mark_attendance')}?{'&'.join(params)}")

    context = {
        'class_name': class_name,
        'grade_id': grade_id, # Pass grade ID
        'grade_name': grade_obj.name, # Pass grade name
        'division_id': division_id,
        'section_id': section_id,
        'enrollments': enrollments,
        'attendance_type': attendance_type,
        'selected_date': selected_date,
        'existing_attendance': existing_attendance,
        'selected_period': period_id,
        'selected_activity': activity_id,
    }
    return render(request, 'students/mark_attendance_class.html', context)


from collections import OrderedDict
from django.db.models import Count, Q
from django.shortcuts import render
from django.utils.timezone import localtime
import calendar
from datetime import date
from django.db.models import Exists, OuterRef


from collections import OrderedDict
from datetime import date
import calendar

from django.shortcuts import render
from django.db.models import Count, Q
from django.utils.timezone import localtime

from .models import Attendance, Grade
from students.models import Student, Division



@role_required(['admin', 'teacher'])
def attendance_list(request):
    """
    Attendance List with:
    - Advanced filters
    - Division-wise summary
    - Monthly Class + Division audit table
    - Sunday & Second Saturday holiday marking
    """

    # -------------------------------------------------
    # GET FILTERS
    # -------------------------------------------------
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    attendance_type = request.GET.get('attendance_type')
    status = request.GET.get('status')
    section = request.GET.get('section')
    grade_id = request.GET.get('grade') # Get grade ID
    division = request.GET.get('division')
    student_id = request.GET.get('student_id')

    # Month / Year for audit
    today = date.today()
    month = int(request.GET.get('month', today.month))
    year = int(request.GET.get('year', today.year))
    current_month_str = today.strftime('%Y-%m')

    month_filter = request.GET.get('month_filter', '').strip()
    if month_filter:
        try:
            m_year, m_month = map(int, month_filter.split('-'))
            import calendar
            _, last_day = calendar.monthrange(m_year, m_month)
            date_from = f"{m_year:04d}-{m_month:02d}-01"
            date_to = f"{m_year:04d}-{m_month:02d}-{last_day:02d}"
        except Exception:
            pass

    active_year = AcademicYear.objects.filter(is_active=True).first()

    # -------------------------------------------------
    # BASE QUERYSET
    # -------------------------------------------------
    attendances = (
        Attendance.objects
        .filter(enrollment__academic_year=active_year)
        .select_related('student', 'enrollment', 'enrollment__division', 'enrollment__grade', 'period', 'activity')
        .order_by('-date', 'enrollment__grade__order', 'enrollment__grade__name', 'student__last_name') # Order by grade object
    )

    # -------------------------------------------------
    # APPLY FILTERS
    # -------------------------------------------------
    if date_from:
        attendances = attendances.filter(date__gte=date_from)

    if date_to:
        attendances = attendances.filter(date__lte=date_to)

    if attendance_type:
        attendances = attendances.filter(attendance_type=attendance_type)

    if status:
        attendances = attendances.filter(status=status)

    if grade_id:
        attendances = attendances.filter(enrollment__grade_id=grade_id) # Filter by grade ID

    if division:
        attendances = attendances.filter(enrollment__division_id=division)
        
    if section:
        attendances = attendances.filter(enrollment__section_id=section)

    if student_id:
        attendances = attendances.filter(
            student__student_id__icontains=student_id
        )

    # -------------------------------------------------
    # CLASSROOM-WISE SUMMARY (GRADE + DIVISION)
    # -------------------------------------------------
    classroom_summary = OrderedDict()
    
    # Pre-populate with all expected classes so they show even if no attendance
    active_enrollments = Enrollment.objects.filter(academic_year=active_year, student__is_active=True).values('section__id', 'section__name', 'grade__id', 'grade__name', 'division__id', 'division__name').distinct()
    for student_cls in active_enrollments:
        if not student_cls['grade__id']: # Skip students without a grade
            continue
        g_id = student_cls['grade__id']
        g_name = student_cls['grade__name']
        d_id = student_cls['division__id']
        d_name = student_cls['division__name'] or 'No Division'
        s_id = student_cls['section__id']
        s_name = student_cls['section__name'] or 'No Section'
        cls_name = f"{s_name} - {g_name} - {d_name}"
        
        classroom_summary[cls_name] = {
            'section_id': s_id,
            'section': s_name,
            'grade_id': g_id,
            'grade_name': g_name,
            'division_id': d_id,
            'division': d_name,
            'present': 0,
            'absent': 0,
            'late': 0,
            'excused': 0,
            'total': 0,
            'last_marker': None,
            'last_updated': None,
            'today_stats': None,
        }

    stats_attendances = attendances
    if attendances.exists():
        dates = list(attendances.values_list('date', flat=True))
        if dates:
            h_dates = get_holiday_dates(min(dates), max(dates))
            stats_attendances = attendances.exclude(date__in=h_dates, status='absent')
            
    if stats_attendances.exists():
        classroom_stats = (
            stats_attendances
            .values(
                'enrollment__section__id',
                'enrollment__section__name',
                'enrollment__grade__id',
                'enrollment__grade__name',
                'enrollment__division__id',
                'enrollment__division__name'
            )
            .annotate(
                total=Count('id'),
                present=Count('id', filter=Q(status='present')),
                absent=Count('id', filter=Q(status='absent')),
                late=Count('id', filter=Q(status='late')),
                excused=Count('id', filter=Q(status='excused')),
            )
            .order_by('enrollment__grade__order', 'enrollment__grade__name', 'enrollment__division__name')
        )

        for stat in classroom_stats:
            grade_id_val = stat['enrollment__grade__id']
            grade_name_val = stat['enrollment__grade__name']
            div_id = stat['enrollment__division__id']
            div_name = stat['enrollment__division__name'] or 'No Division'
            sec_id = stat['enrollment__section__id']
            sec_name = stat['enrollment__section__name'] or 'No Section'

            classroom_name = f"{sec_name} - {grade_name_val} - {div_name}"

            latest_entry = (
                attendances
                .filter(
                    enrollment__grade_id=grade_id_val,
                    enrollment__division_id=div_id
                )
                .order_by('-updated_at', '-created_at', '-id')
                .first()
            )

            last_marker = getattr(latest_entry, 'marked_by', None)
            last_updated = None

            if latest_entry:
                last_dt = (
                    getattr(latest_entry, 'updated_at', None)
                    or getattr(latest_entry, 'created_at', None)
                )
                if last_dt:
                    last_updated = localtime(last_dt)

            if classroom_name in classroom_summary:
                classroom_summary[classroom_name].update({
                    'present': stat['present'],
                    'absent': stat['absent'],
                    'late': stat['late'],
                    'excused': stat['excused'],
                    'total': stat['total'],
                    'last_marker': last_marker,
                    'last_updated': last_updated,
                })
            else:
                classroom_summary[classroom_name] = {
                    'section_id': sec_id,
                    'section': sec_name,
                    'grade_id': grade_id_val,
                    'grade_name': grade_name_val,
                    'division_id': div_id,
                    'division': div_name,
                    'present': stat['present'],
                    'absent': stat['absent'],
                    'late': stat['late'],
                    'excused': stat['excused'],
                    'total': stat['total'],
                    'last_marker': last_marker,
                    'last_updated': last_updated,
                    'today_stats': None,
                }
                
    # -------------------------------------------------
    # TODAY'S CLASSROOM-WISE SUMMARY (GRADE + DIVISION)
    # -------------------------------------------------
    
    updated_classrooms = []
    not_updated_classrooms = []
    
    
    today_attendances = Attendance.objects.filter(date=today, enrollment__academic_year=active_year).select_related('student', 'enrollment', 'enrollment__division', 'enrollment__grade')
    
    if today_attendances.exists():
        today_stats = (
            today_attendances
            .values(
                'enrollment__section__name',
                'enrollment__grade__name',
                'enrollment__division__id',
                'enrollment__division__name'
            )
            .annotate(
                total=Count('id'),
                present=Count('id', filter=Q(status='present')),
                absent=Count('id', filter=Q(status='absent')),
                late=Count('id', filter=Q(status='late')),
                excused=Count('id', filter=Q(status='excused')),
            )
        )
        for stat in today_stats:
            grade_name_val = stat['enrollment__grade__name']
            div_name_val = stat['enrollment__division__name'] or 'No Division'
            sec_name_val = stat['enrollment__section__name'] or 'No Section'
            cls_name = f"{sec_name_val} - {grade_name_val} - {div_name_val}"
            
            if cls_name in classroom_summary:
                classroom_summary[cls_name]['today_stats'] = {
                    'total': stat['total'],
                    'present': stat['present'],
                    'absent': stat['absent'],
                    'late': stat['late'],
                    'excused': stat['excused'],
                }

    # Now populate updated/not_updated lists based on today_stats
    for cls_name, info in classroom_summary.items():
        if info['today_stats']:
            updated_classrooms.append(cls_name)
        else:
            not_updated_classrooms.append(cls_name)

    # -------------------------------------------------
    # RENDER CONTEXT
    # -------------------------------------------------
    
    # Exclude students with division 'None' from division_wise summary
    division_summary = {k: v for k, v in classroom_summary.items() if v['division'] != 'No Division'}

    context = {
        'attendances': attendances,
        'classroom_summary': classroom_summary,
        'division_summary': division_summary,
        'updated_classrooms': updated_classrooms,
        'not_updated_classrooms': not_updated_classrooms,

        # For the drop-downs
        'grades': Grade.objects.all().order_by('order', 'name'), # Fetch Grade objects
        'divisions': Division.objects.all(),
        'sections': Section.objects.all().order_by('order', 'name'),
        
        # State
        'current_month_str': current_month_str,
        'current_filters': {
            'month_filter': month_filter or current_month_str,
            'current_month_str': current_month_str,
            'date_from': date_from,
            'date_to': date_to,
            'attendance_type': attendance_type,
            'status': status,
            'student_id': student_id,
            'section': section,
            'grade': grade_id, # Use grade_id
            'division': division
        },
    }

    return render(request, 'students/attendance_list.html', context)

@role_required(['admin', 'teacher'])
def today_attendance_view(request):
    active_year = AcademicYear.objects.filter(is_active=True).first()
    if not active_year:
        messages.error(request, 'Please set an active academic year to view attendance.')
        return redirect('students:home')

    today = date.today()
    today_holiday = Holiday.objects.filter(date=today).first()
    enrollments = Enrollment.objects.filter(
        academic_year=active_year, 
        student__is_active=True
    ).select_related('student', 'grade', 'division', 'section')

    attendances = Attendance.objects.filter(date=today, attendance_type='daily')
    att_map = {att.student_id: att.status for att in attendances}

    status_display_map = {
        'present': 'Present',
        'absent': 'Absent',
        'late': 'Late',
        'excused': 'Excused',
        'not_marked': 'Not Marked',
        'not marked': 'Not Marked',
    }
    student_stats = []
    for env in enrollments:
        raw_status = att_map.get(env.student_id, 'not_marked')
        status = raw_status.replace(' ', '_')
        env_grade = env.grade
        student_holiday = Holiday.objects.filter(date=today).filter(Q(grades__isnull=True) | Q(grades=env_grade)).first() if env_grade else Holiday.objects.filter(date=today, grades__isnull=True).first()

        status_disp = status_display_map.get(status, status_display_map.get(raw_status, 'Not Marked'))
        if student_holiday and raw_status == 'not_marked':
            status = 'holiday'
            status_disp = f"Holiday ({student_holiday.title})"

        student_stats.append({
            'enrollment': env,
            'student': env.student,
            'status': status,
            'status_display': status_disp,
        })

    # Custom Sorting: First 11, then 12, then Degree, then others
    def get_today_attendance_sort_key(stat):
        env = stat['enrollment']
        g_name = (env.grade.name.upper() if env.grade else '').strip()
        sec_name = (env.section.name.upper() if env.section else (env.grade.section.name.upper() if env.grade and env.grade.section else '')).strip()

        if '11' in g_name:
            cat = 1
        elif '12' in g_name:
            cat = 2
        elif 'DEGREE' in sec_name or 'YEAR' in g_name or 'DEGREE' in g_name:
            cat = 3
        else:
            cat = 4

        g_order = getattr(env.grade, 'order', 999) if env.grade else 999
        d_name = env.division.name if env.division else 'ZZZ'
        s_first = env.student.first_name if env.student else ''
        s_last = env.student.last_name if env.student else ''

        return (cat, g_order, g_name, d_name, s_first, s_last)

    student_stats.sort(key=get_today_attendance_sort_key)

    present_count = len([s for s in student_stats if s['status'] == 'present'])
    absent_count = len([s for s in student_stats if s['status'] == 'absent'])
    late_count = len([s for s in student_stats if s['status'] == 'late'])
    excused_count = len([s for s in student_stats if s['status'] == 'excused'])
    not_marked_count = len([s for s in student_stats if s['status'] == 'not_marked'])
    total_present_all = present_count + late_count + excused_count

    context = {
        'today': today,
        'student_stats': student_stats,
        'present_count': present_count,
        'absent_count': absent_count,
        'late_count': late_count,
        'excused_count': excused_count,
        'not_marked_count': not_marked_count,
        'total_present_all': total_present_all,
        'total_count': len(student_stats),
        'today_holiday': today_holiday,
    }
    return render(request, 'students/today_attendance.html', context)

@role_required(['admin', 'teacher', 'ntstaff'])
def hostel_movement_list(request):
    """List hostel movements with in-window departure creation and return modals"""
    import json
    from django.db.models import Q
    movements = HostelMovement.objects.select_related('student')

    # Calculate Stats
    hostel_students = Student.objects.filter(student_type='hostel', is_active=True).exclude(alumni_record__isnull=False).order_by('last_name', 'first_name')
    total_hostel_students = hostel_students.count()
    
    # Away students are those with an unreturned movement
    unreturned_qs = HostelMovement.objects.filter(is_returned=False, student__is_active=True, student__student_type='hostel').select_related('student')
    away_students = unreturned_qs.values('student').distinct().count()
    present_students = max(0, total_hostel_students - away_students)

    away_student_ids = set(unreturned_qs.values_list('student_id', flat=True))
    away_students_dict = {
        str(m.student_id): {
            'name': m.student.full_name,
            'student_code': m.student.student_id,
            'class_name': m.student.class_name,
            'dep_date': m.departure_date.strftime('%d %b %Y') if m.departure_date else '',
            'dep_time': m.departure_time.strftime('%I:%M %p') if m.departure_time else '',
            'escort': m.escorting_person or '',
            'movement_id': m.id,
        }
        for m in unreturned_qs
    }
    away_students_json = json.dumps(away_students_dict)

    # Filters
    student_id = request.GET.get('student_id')
    is_returned = request.GET.get('is_returned')
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')

    if student_id:
        movements = movements.filter(
            Q(student__student_id__icontains=student_id) | 
            Q(student__first_name__icontains=student_id) |
            Q(student__last_name__icontains=student_id)
        )
    if is_returned is not None and is_returned != '':
        movements = movements.filter(is_returned=is_returned == '1')
    if date_from:
        movements = movements.filter(departure_date__gte=date_from)
    if date_to:
        movements = movements.filter(departure_date__lte=date_to)

    movements = movements.order_by('-departure_date', '-departure_time')

    # Current date and time formatted for HTML inputs
    now = timezone.localtime(timezone.now()) if timezone.is_aware(timezone.now()) else timezone.now()
    default_date = now.strftime('%Y-%m-%d')
    default_time = now.strftime('%H:%M')

    context = {
        'movements': movements,
        'hostel_students': hostel_students,
        'away_student_ids': away_student_ids,
        'away_students_dict': away_students_dict,
        'away_students_json': away_students_json,
        'default_date': default_date,
        'default_time': default_time,
        'stats': {
            'total': total_hostel_students,
            'present': present_students,
            'away': away_students
        },
        'current_filters': {
            'student_id': student_id,
            'is_returned': is_returned,
            'date_from': date_from,
            'date_to': date_to,
        }
    }
    return render(request, 'students/hostel_movement_list.html', context)


@role_required(['admin', 'teacher', 'ntstaff'])
def hostel_movement_create(request):
    """Create hostel movement record (handles in-window modal and standalone form)"""
    import json
    now = timezone.localtime(timezone.now()) if timezone.is_aware(timezone.now()) else timezone.now()
    default_date = now.strftime('%Y-%m-%d')
    default_time = now.strftime('%H:%M')

    if request.method == 'POST':
        # Support multiple students ('students') as well as single ('student')
        raw_ids = list(request.POST.getlist('students'))
        single_id = request.POST.get('student')
        if single_id:
            raw_ids.append(single_id)

        # Preserve order and deduplicate valid non-empty IDs
        student_ids = []
        seen_ids = set()
        for sid in raw_ids:
            sid_clean = str(sid).strip()
            if sid_clean and sid_clean not in seen_ids:
                seen_ids.add(sid_clean)
                student_ids.append(sid_clean)

        departure_date = request.POST.get('departure_date') or default_date
        departure_time = request.POST.get('departure_time') or default_time
        escorting_person = request.POST.get('escorting_person', '').strip()
        reason = request.POST.get('reason', '').strip()
        expected_return_date = request.POST.get('expected_return_date') or None

        if not student_ids:
            messages.error(request, 'Please select at least one student.')
            return redirect(request.POST.get('next') or 'students:hostel_movement_list')

        created_names = []
        skipped_away = []

        for sid in student_ids:
            student = Student.objects.filter(id=sid, student_type='hostel').first()
            if not student:
                continue

            # Check if student is already marked as away (prevent double out entry)
            active_movement = HostelMovement.objects.filter(
                student=student,
                is_returned=False
            ).order_by('-departure_date', '-departure_time').first()

            if active_movement:
                dep_date_str = active_movement.departure_date.strftime('%d %b %Y') if active_movement.departure_date else 'earlier'
                skipped_away.append(f"{student.full_name} (already away since {dep_date_str})")
                continue

            HostelMovement.objects.create(
                student=student,
                departure_date=departure_date,
                departure_time=departure_time,
                escorting_person=escorting_person,
                reason=reason,
                expected_return_date=expected_return_date,
            )
            created_names.append(student.full_name)

        if created_names:
            if len(created_names) == 1:
                messages.success(request, f'Movement logged successfully for {created_names[0]}.')
            else:
                messages.success(request, f'Movement logged successfully for {len(created_names)} students: {", ".join(created_names)}.')

        if skipped_away:
            messages.warning(
                request,
                f"Skipped already-away student(s): {'; '.join(skipped_away)}. Please record their return first."
            )

        if not created_names and not skipped_away:
            messages.error(request, 'No valid hostel students were selected.')

        next_url = request.POST.get('next')
        if next_url:
            return redirect(next_url)
        return redirect('students:hostel_movement_list')

    hostel_students = Student.objects.filter(student_type='hostel', is_active=True).exclude(alumni_record__isnull=False).order_by('last_name', 'first_name')
    unreturned_qs = HostelMovement.objects.filter(is_returned=False, student__is_active=True, student__student_type='hostel').select_related('student')
    away_student_ids = set(unreturned_qs.values_list('student_id', flat=True))
    away_students_dict = {
        str(m.student_id): {
            'name': m.student.full_name,
            'student_code': m.student.student_id,
            'class_name': m.student.class_name,
            'dep_date': m.departure_date.strftime('%d %b %Y') if m.departure_date else '',
            'dep_time': m.departure_time.strftime('%I:%M %p') if m.departure_time else '',
            'escort': m.escorting_person or '',
            'movement_id': m.id,
        }
        for m in unreturned_qs
    }
    away_students_json = json.dumps(away_students_dict)

    context = {
        'hostel_students': hostel_students,
        'away_student_ids': away_student_ids,
        'away_students_dict': away_students_dict,
        'away_students_json': away_students_json,
        'default_date': default_date,
        'default_time': default_time,
    }
    return render(request, 'students/hostel_movement_create.html', context)


@role_required(['admin', 'teacher', 'ntstaff'])
def hostel_movement_update(request, pk):
    """Update hostel movement / Mark as returned / Full edit to handle miss-entries"""
    movement = get_object_or_404(HostelMovement, pk=pk)
    now = timezone.localtime(timezone.now()) if timezone.is_aware(timezone.now()) else timezone.now()
    default_date = now.strftime('%Y-%m-%d')
    default_time = now.strftime('%H:%M')

    if request.method == 'POST':
        # Check if full edit form submitted (contains departure_date)
        if 'departure_date' in request.POST:
            student_id = request.POST.get('student')
            if student_id and int(student_id) != movement.student_id:
                new_student = get_object_or_404(Student, id=student_id, student_type='hostel')
                is_returned_candidate = request.POST.get('is_returned') in ['on', '1', 'true', True]
                if not is_returned_candidate and HostelMovement.objects.filter(student=new_student, is_returned=False).exclude(pk=movement.pk).exists():
                    messages.error(request, f"Cannot reassign: {new_student.full_name} is already marked as Away on another record.")
                    return redirect('students:hostel_movement_update', pk=pk)
                movement.student = new_student

            departure_date = request.POST.get('departure_date') or default_date
            departure_time = request.POST.get('departure_time') or default_time
            escorting_person = request.POST.get('escorting_person', '').strip()
            reason = request.POST.get('reason', '').strip()
            expected_return_date = request.POST.get('expected_return_date') or None

            movement.departure_date = departure_date
            movement.departure_time = departure_time
            movement.escorting_person = escorting_person
            movement.reason = reason
            movement.expected_return_date = expected_return_date

            is_returned = request.POST.get('is_returned') in ['on', '1', 'true', True]
        else:
            # Quick return modal submitted
            is_returned_val = request.POST.get('is_returned')
            if is_returned_val is not None:
                is_returned = is_returned_val in ['on', '1', 'true', True]
            else:
                is_returned = True

        arrival_date = request.POST.get('arrival_date') or default_date
        arrival_time = request.POST.get('arrival_time') or default_time
        return_escorting_person = request.POST.get('return_escorting_person', '').strip()
        sign = request.POST.get('sign', '').strip()
        remarks = request.POST.get('remarks', '').strip()

        movement.arrival_date = arrival_date if is_returned else None
        movement.arrival_time = arrival_time if is_returned else None
        movement.return_escorting_person = return_escorting_person if is_returned else ''
        movement.sign = sign
        movement.remarks = remarks
        movement.is_returned = is_returned
        movement.save()

        # Handle additional co-returning students selected in the Return form
        extra_returned_names = []
        if is_returned:
            raw_extra = list(request.POST.getlist('extra_movements'))
            single_extra = request.POST.get('extra_movement_select')
            if single_extra:
                raw_extra.append(single_extra)

            extra_ids = []
            seen_extra = {str(movement.pk)}
            for mid in raw_extra:
                mid_clean = str(mid).strip()
                if mid_clean and mid_clean not in seen_extra:
                    seen_extra.add(mid_clean)
                    extra_ids.append(mid_clean)

            if extra_ids:
                extra_movements = HostelMovement.objects.filter(
                    id__in=extra_ids,
                    is_returned=False
                ).select_related('student')
                for em in extra_movements:
                    em.arrival_date = arrival_date
                    em.arrival_time = arrival_time
                    em.return_escorting_person = return_escorting_person
                    if sign:
                        em.sign = sign
                    if remarks:
                        em.remarks = remarks
                    em.is_returned = True
                    em.save()
                    extra_returned_names.append(em.student.full_name)

        if extra_returned_names:
            all_names = [movement.student.full_name] + extra_returned_names
            messages.success(request, f'Marked {len(all_names)} students as returned: {", ".join(all_names)}.')
        else:
            status_text = "marked as returned" if is_returned else "updated"
            messages.success(request, f'Movement record for {movement.student.full_name} {status_text}.')
        
        next_url = request.POST.get('next')
        if next_url:
            return redirect(next_url)
        return redirect('students:hostel_movement_list')

    hostel_students = Student.objects.filter(student_type='hostel', is_active=True).exclude(alumni_record__isnull=False).order_by('last_name', 'first_name')
    other_away_movements = HostelMovement.objects.filter(
        is_returned=False,
        student__is_active=True,
        student__student_type='hostel'
    ).exclude(pk=movement.pk).select_related('student').order_by('student__last_name', 'student__first_name')
    context = {
        'movement': movement,
        'hostel_students': hostel_students,
        'other_away_movements': other_away_movements,
        'default_date': default_date,
        'default_time': default_time,
    }
    return render(request, 'students/hostel_movement_update.html', context)


@role_required(['admin', 'teacher', 'ntstaff'])
def hostel_movement_delete(request, pk):
    """Delete a hostel movement record to handle miss-entries"""
    movement = get_object_or_404(HostelMovement, pk=pk)
    student_name = movement.student.full_name
    if request.method == 'POST':
        movement.delete()
        messages.success(request, f'Movement record for {student_name} deleted successfully.')
        next_url = request.POST.get('next')
        if next_url:
            return redirect(next_url)
        return redirect('students:hostel_movement_list')
    return redirect(request.GET.get('next') or 'students:hostel_movement_list')


# ==========================================
# HOSTEL DASHBOARD, ACTIVITIES & ATTENDANCE
# ==========================================

@role_required(['admin', 'teacher', 'ntstaff', 'accountant'])
def hostel_dashboard(request):
    """Hostel Command Center and Overview Dashboard"""
    today = timezone.now().date()
    now = timezone.localtime(timezone.now()) if timezone.is_aware(timezone.now()) else timezone.now()
    default_date = now.strftime('%Y-%m-%d')
    default_time = now.strftime('%H:%M')
    
    # 1. Total active hostel students
    hostel_students = Student.objects.filter(student_type='hostel', is_active=True).exclude(alumni_record__isnull=False).order_by('last_name', 'first_name')
    total_hostel_students = hostel_students.count()
    
    # 2. Movement stats (Students currently away / unreturned)
    unreturned_movements = HostelMovement.objects.filter(
        is_returned=False, 
        student__is_active=True,
        student__student_type='hostel'
    ).select_related('student').order_by('-departure_date', '-departure_time')
    away_students_count = unreturned_movements.values('student_id').distinct().count()
    present_students_count = max(0, total_hostel_students - away_students_count)
    import json
    away_student_ids = set(unreturned_movements.values_list('student_id', flat=True))
    away_students_dict = {
        str(m.student_id): {
            'name': m.student.full_name,
            'student_code': m.student.student_id,
            'class_name': m.student.class_name,
            'dep_date': m.departure_date.strftime('%d %b %Y') if m.departure_date else '',
            'dep_time': m.departure_time.strftime('%I:%M %p') if m.departure_time else '',
            'escort': m.escorting_person or '',
            'movement_id': m.id,
        }
        for m in unreturned_movements
    }
    away_students_json = json.dumps(away_students_dict)
    
    # 3. Active Activities and today's attendance summary
    activities = HostelActivity.objects.filter(is_active=True).order_by('order', 'name')
    activities_stats = []
    
    for act in activities:
        att_qs = HostelAttendance.objects.filter(activity=act, date=today)
        marked_count = att_qs.count()
        present_count = att_qs.filter(status='present').count()
        absent_count = att_qs.filter(status='absent').count()
        late_count = att_qs.filter(status='late').count()
        excused_count = att_qs.filter(status='excused').count()
        is_marked = marked_count > 0
        
        activities_stats.append({
            'activity': act,
            'is_marked': is_marked,
            'marked_count': marked_count,
            'present_count': present_count,
            'absent_count': absent_count,
            'late_count': late_count,
            'excused_count': excused_count,
            'total_students': total_hostel_students,
        })
        
    # 4. Recent movements (last 6)
    recent_movements = HostelMovement.objects.select_related('student').order_by('-departure_date', '-departure_time')[:6]
    
    # 5. Recent attendance logs (last 8)
    recent_attendances = HostelAttendance.objects.select_related('student', 'activity').order_by('-date', '-created_at')[:8]
    
    context = {
        'total_hostel_students': total_hostel_students,
        'present_students_count': present_students_count,
        'away_students_count': away_students_count,
        'unreturned_movements': unreturned_movements[:8],
        'away_student_ids': away_student_ids,
        'away_students_dict': away_students_dict,
        'away_students_json': away_students_json,
        'hostel_students': hostel_students,
        'default_date': default_date,
        'default_time': default_time,
        'activities_stats': activities_stats,
        'recent_movements': recent_movements,
        'recent_attendances': recent_attendances,
        'today': today,
    }
    return render(request, 'students/hostel_dashboard.html', context)


@role_required(['admin', 'teacher', 'ntstaff'])
def hostel_activity_list(request):
    """CRUD List and Management for Hostel Activities"""
    activities = HostelActivity.objects.all().order_by('order', 'name')
    
    activities_with_counts = []
    for act in activities:
        total_records = act.attendances.count()
        activities_with_counts.append({
            'activity': act,
            'total_records': total_records,
        })
        
    context = {
        'activities': activities_with_counts,
    }
    return render(request, 'students/hostel_activity_list.html', context)


@role_required(['admin', 'teacher', 'ntstaff'])
def hostel_activity_create(request):
    """Create a new Hostel Activity"""
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        time_slot = request.POST.get('time_slot', '').strip()
        icon = request.POST.get('icon', 'fa-calendar-check').strip() or 'fa-calendar-check'
        color = request.POST.get('color', '#6366f1').strip() or '#6366f1'
        order = request.POST.get('order', 0)
        is_active = request.POST.get('is_active') == 'on' or request.POST.get('is_active') == '1'
        
        if not name:
            messages.error(request, "Activity name is required.")
            return redirect('students:hostel_activity_list')
            
        try:
            order = int(order)
        except ValueError:
            order = 0
            
        activity = HostelActivity.objects.create(
            name=name,
            description=description,
            time_slot=time_slot,
            icon=icon,
            color=color,
            order=order,
            is_active=is_active
        )
        messages.success(request, f"Hostel Activity '{activity.name}' created successfully!")
        return redirect('students:hostel_activity_list')
        
    return redirect('students:hostel_activity_list')


@role_required(['admin', 'teacher', 'ntstaff'])
def hostel_activity_edit(request, pk):
    """Edit an existing Hostel Activity"""
    activity = get_object_or_404(HostelActivity, pk=pk)
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        time_slot = request.POST.get('time_slot', '').strip()
        icon = request.POST.get('icon', 'fa-calendar-check').strip() or 'fa-calendar-check'
        color = request.POST.get('color', '#6366f1').strip() or '#6366f1'
        order = request.POST.get('order', 0)
        is_active = request.POST.get('is_active') == 'on' or request.POST.get('is_active') == '1'
        
        if not name:
            messages.error(request, "Activity name cannot be empty.")
            return redirect('students:hostel_activity_list')
            
        try:
            order = int(order)
        except ValueError:
            order = 0
            
        activity.name = name
        activity.description = description
        activity.time_slot = time_slot
        activity.icon = icon
        activity.color = color
        activity.order = order
        activity.is_active = is_active
        activity.save()
        
        messages.success(request, f"Hostel Activity '{activity.name}' updated successfully!")
        return redirect('students:hostel_activity_list')
        
    return redirect('students:hostel_activity_list')


@role_required(['admin', 'ntstaff'])
def hostel_activity_delete(request, pk):
    """Delete a Hostel Activity"""
    activity = get_object_or_404(HostelActivity, pk=pk)
    if request.method == 'POST':
        name = activity.name
        activity.delete()
        messages.success(request, f"Hostel Activity '{name}' deleted successfully.")
        return redirect('students:hostel_activity_list')
    return redirect('students:hostel_activity_list')


@role_required(['admin', 'teacher', 'ntstaff'])
def hostel_activity_toggle(request, pk):
    """Toggle active status of a Hostel Activity"""
    activity = get_object_or_404(HostelActivity, pk=pk)
    activity.is_active = not activity.is_active
    activity.save()
    status_text = "activated" if activity.is_active else "disabled"
    messages.success(request, f"Activity '{activity.name}' {status_text} successfully.")
    return redirect('students:hostel_activity_list')


@role_required(['admin', 'teacher', 'ntstaff'])
def hostel_attendance_mark(request):
    """
    Mark activity-based hostel attendance.
    Displays activities as interactive buttons. Clicking an activity button selects it and displays the student list.
    """
    today_str = timezone.now().date().isoformat()
    selected_date_str = request.GET.get('date', today_str)
    try:
        selected_date = datetime.strptime(selected_date_str, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        selected_date = timezone.now().date()
        selected_date_str = selected_date.isoformat()
        
    activities = HostelActivity.objects.filter(is_active=True).order_by('order', 'name')
    if not activities.exists():
        messages.warning(request, "No active hostel activities found. Please create an activity first.")
        return redirect('students:hostel_activity_list')
        
    activity_id = request.GET.get('activity')
    selected_activity = None
    if activity_id:
        selected_activity = HostelActivity.objects.filter(id=activity_id, is_active=True).first()
        
    # If no activity specified or invalid, default to the first active activity
    if not selected_activity and activities.exists():
        selected_activity = activities.first()
        
    # Class / Grade filter (optional)
    grade_id = request.GET.get('grade')
    grades = Grade.objects.all().order_by('order', 'name')
    
    # Get all active hostel students
    hostel_students = Student.objects.filter(
        student_type='hostel',
        is_active=True
    ).exclude(alumni_record__isnull=False).select_related('user_profile').prefetch_related('enrollments', 'enrollments__grade', 'enrollments__division')
    
    if grade_id:
        hostel_students = hostel_students.filter(enrollments__grade_id=grade_id, enrollments__academic_year__is_active=True)
        
    # Unreturned movements (away students)
    unreturned_movements = HostelMovement.objects.filter(
        departure_date__lte=selected_date,
        student__student_type='hostel'
    ).filter(
        Q(is_returned=False) | Q(arrival_date__gt=selected_date)
    ).select_related('student')
    
    away_students_map = {m.student_id: m for m in unreturned_movements}
    
    # Pre-fetch existing attendance records for the selected activity & date
    existing_attendances = {}
    if selected_activity:
        for att in HostelAttendance.objects.filter(activity=selected_activity, date=selected_date).select_related('student'):
            existing_attendances[att.student_id] = att
            
    # Calculate status badge for each activity button on the selected date
    activity_buttons_data = []
    for act in activities:
        total_marked = HostelAttendance.objects.filter(activity=act, date=selected_date).count()
        present_count = HostelAttendance.objects.filter(activity=act, date=selected_date, status='present').count()
        activity_buttons_data.append({
            'activity': act,
            'is_selected': selected_activity and selected_activity.id == act.id,
            'is_marked': total_marked > 0,
            'total_marked': total_marked,
            'present_count': present_count,
        })
        
    # Handle POST Submission (Saving Attendance)
    if request.method == 'POST':
        submitted_activity_id = request.POST.get('activity_id')
        submitted_date_str = request.POST.get('date')
        
        target_activity = get_object_or_404(HostelActivity, id=submitted_activity_id)
        try:
            target_date = datetime.strptime(submitted_date_str, '%Y-%m-%d').date()
        except (ValueError, TypeError):
            target_date = selected_date
            
        marked_by_name = request.user.get_full_name() or request.user.username
        saved_count = 0
        
        all_hostel_students = Student.objects.filter(student_type='hostel', is_active=True).exclude(alumni_record__isnull=False)
        for st in all_hostel_students:
            status_val = request.POST.get(f'status_{st.id}')
            if status_val:
                remarks_val = request.POST.get(f'remarks_{st.id}', '').strip()
                HostelAttendance.objects.update_or_create(
                    student=st,
                    activity=target_activity,
                    date=target_date,
                    defaults={
                        'status': status_val,
                        'remarks': remarks_val,
                        'marked_by': marked_by_name,
                    }
                )
                saved_count += 1
                
        messages.success(
            request, 
            f"✅ Attendance recorded successfully for '{target_activity.name}' on {target_date.strftime('%d %b %Y')} ({saved_count} students)."
        )
        return redirect(f"{reverse('students:hostel_attendance_mark')}?date={target_date.isoformat()}&activity={target_activity.id}" + (f"&grade={grade_id}" if grade_id else ""))
        
    # Prepare student rows for template sorted by Class & Division, then Name
    students_list = list(hostel_students)
    
    def get_student_sort_key(st):
        curr = st.current_enrollment
        grade_order = curr.grade.order if (curr and curr.grade and curr.grade.order is not None) else 999
        grade_name = curr.grade.name if (curr and curr.grade) else "ZZZ"
        div_name = curr.division.name if (curr and curr.division) else "ZZZ"
        first_name = st.first_name or ""
        last_name = st.last_name or ""
        return (grade_order, grade_name, div_name, first_name.lower(), last_name.lower(), st.student_id or "")

    students_list.sort(key=get_student_sort_key)

    students_data = []
    for st in students_list:
        existing_att = existing_attendances.get(st.id)
        is_away = st.id in away_students_map
        movement = away_students_map.get(st.id)
        
        if existing_att:
            current_status = existing_att.status
            current_remarks = existing_att.remarks
        else:
            current_status = 'excused' if is_away else 'present'
            current_remarks = ""
            
        students_data.append({
            'student': st,
            'class_name': st.class_name,
            'existing_attendance': existing_att,
            'is_away': is_away,
            'movement': movement,
            'current_status': current_status,
            'current_remarks': current_remarks,
        })
        
    context = {
        'selected_date': selected_date,
        'selected_date_str': selected_date_str,
        'activities': activities,
        'selected_activity': selected_activity,
        'activity_buttons_data': activity_buttons_data,
        'students_data': students_data,
        'total_students_count': len(students_data),
        'grades': grades,
        'selected_grade_id': grade_id,
        'is_already_marked': len(existing_attendances) > 0,
    }
    return render(request, 'students/hostel_attendance_mark.html', context)


@role_required(['admin', 'teacher', 'ntstaff', 'accountant'])
def hostel_attendance_list(request):
    """Hostel Attendance Logs, Reports & History"""
    activities = HostelActivity.objects.all().order_by('order', 'name')
    grades = Grade.objects.all().order_by('order', 'name')
    
    attendances = HostelAttendance.objects.select_related('student', 'activity').order_by('-date', 'activity__order', 'student__last_name')
    
    # Filters
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    activity_id = request.GET.get('activity')
    status_filter = request.GET.get('status')
    student_query = request.GET.get('student')
    grade_id = request.GET.get('grade')
    
    # Default to current month or today if no filters
    if not date_from and not date_to and not activity_id and not student_query:
        today = timezone.now().date()
        date_from = date(today.year, today.month, 1).isoformat()
        date_to = today.isoformat()
        
    if date_from:
        attendances = attendances.filter(date__gte=date_from)
    if date_to:
        attendances = attendances.filter(date__lte=date_to)
    if activity_id:
        attendances = attendances.filter(activity_id=activity_id)
    if status_filter:
        attendances = attendances.filter(status=status_filter)
    if student_query:
        attendances = attendances.filter(
            Q(student__student_id__icontains=student_query) |
            Q(student__first_name__icontains=student_query) |
            Q(student__last_name__icontains=student_query)
        )
    if grade_id:
        attendances = attendances.filter(student__enrollments__grade_id=grade_id, student__enrollments__academic_year__is_active=True)
        
    # Summary stats
    total_records = attendances.count()
    present_records = attendances.filter(status='present').count()
    absent_records = attendances.filter(status='absent').count()
    late_records = attendances.filter(status='late').count()
    excused_records = attendances.filter(status='excused').count()
    
    # Export CSV check
    if request.GET.get('export') == 'csv':
        import csv
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="Hostel_Attendance_{date_from}_to_{date_to}.csv"'
        writer = csv.writer(response)
        writer.writerow(['Date', 'Activity', 'Student ID', 'Student Name', 'Class', 'Status', 'Remarks', 'Marked By'])
        for a in attendances:
            writer.writerow([
                a.date,
                a.activity.name,
                a.student.student_id,
                a.student.full_name,
                a.student.class_name,
                a.get_status_display(),
                a.remarks,
                a.marked_by,
            ])
        return response
        
    context = {
        'attendances': attendances[:300], # Limit display for performance
        'total_records': total_records,
        'present_records': present_records,
        'absent_records': absent_records,
        'late_records': late_records,
        'excused_records': excused_records,
        'activities': activities,
        'grades': grades,
        'current_filters': {
            'date_from': date_from,
            'date_to': date_to,
            'activity': activity_id,
            'status': status_filter,
            'student': student_query,
            'grade': grade_id,
        }
    }
    return render(request, 'students/hostel_attendance_list.html', context)


@role_required(['admin', 'teacher'])
def exam_type_list(request):
    """List all exam types"""
    exam_types = ExamType.objects.all()
    context = {
        'exam_types': exam_types,
    }
    return render(request, 'students/exam_type_list.html', context)


@role_required(['admin', 'teacher'])
def exam_type_create(request):
    """Create a new exam type"""
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        subject_type = request.POST.get('subject_type', 'all')
        section_id = request.POST.get('section')
        order = request.POST.get('order', 0)
        is_published = request.POST.get('is_published') == 'on'
        subject_ids = request.POST.getlist('subjects')

        if not name:
            messages.error(request, 'Exam type name is required.')
            return redirect('students:exam_type_create')

        # Check if exam type already exists
        if ExamType.objects.filter(name__iexact=name).exists():
            messages.error(request, f'Exam type "{name}" already exists.')
            return redirect('students:exam_type_create')

        try:
            order = int(order) if order else 0
        except:
            order = 0

        section = None
        if section_id:
            section = Section.objects.filter(id=section_id).first()

        from django.db import transaction

        with transaction.atomic():
            exam_type = ExamType.objects.create(
                name=name,
                description=description,
                subject_type=subject_type,
                section=section,
                order=order,
                is_published=is_published,
            )
            exam_type.subjects.set(subject_ids)
        
        messages.success(request, f'Exam type "{exam_type.name}" created successfully!')
        return redirect('students:exam_type_list')

    # Pass the choices to the template
    sections = Section.objects.all().order_by('order', 'name')
    subjects = Subject.objects.filter(is_active=True).select_related('grade', 'division', 'section').order_by('grade__order', 'grade__name', 'subject_type', 'name')
    context = {
        'subject_type_choices': ExamType.SUBJECT_TYPE_CHOICES,
        'sections': sections,
        'subjects': subjects,
    }
    return render(request, 'students/exam_type_create.html', context)


@role_required(['admin', 'teacher'])
def exam_type_update(request, pk):
    """Update an exam type"""
    exam_type = get_object_or_404(ExamType, pk=pk)

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        subject_type = request.POST.get('subject_type', 'all')
        section_id = request.POST.get('section')
        order = request.POST.get('order', 0)
        is_published = request.POST.get('is_published') == 'on'
        subject_ids = request.POST.getlist('subjects')

        if not name:
            messages.error(request, 'Exam type name is required.')
            return redirect('students:exam_type_update', pk=pk)

        # Check if name already exists (excluding current)
        if ExamType.objects.filter(name__iexact=name).exclude(pk=pk).exists():
            messages.error(request, f'Exam type "{name}" already exists.')
            return redirect('students:exam_type_update', pk=pk)

        try:
            order = int(order) if order else 0
        except:
            order = exam_type.order

        section = None
        if section_id:
            section = Section.objects.filter(id=section_id).first()

        from django.db import transaction

        with transaction.atomic():
            exam_type.name = name
            exam_type.description = description
            exam_type.subject_type = subject_type
            exam_type.section = section
            exam_type.order = order
            exam_type.is_published = is_published
            exam_type.save()
            exam_type.subjects.set(subject_ids)

        messages.success(request, f'Exam type "{exam_type.name}" updated successfully!')
        return redirect('students:exam_type_list')

    sections = Section.objects.all().order_by('order', 'name')
    subjects = Subject.objects.filter(is_active=True).select_related('grade', 'division', 'section').order_by('grade__order', 'grade__name', 'subject_type', 'name')
    selected_subject_ids = set(exam_type.subjects.values_list('id', flat=True))
    context = {
        'exam_type': exam_type,
        'subject_type_choices': ExamType.SUBJECT_TYPE_CHOICES,
        'sections': sections,
        'subjects': subjects,
        'selected_subject_ids': selected_subject_ids,
    }
    return render(request, 'students/exam_type_update.html', context)


@role_required(['admin', 'teacher'])
def exam_type_delete(request, pk):
    """Delete an exam type"""
    exam_type = get_object_or_404(ExamType, pk=pk)

    if request.method == 'POST':
        name = exam_type.name
        exam_type.delete()
        messages.success(request, f'Exam type "{name}" deleted successfully!')
        return redirect('students:exam_type_list')

    context = {
        'exam_type': exam_type,
    }
    return render(request, 'students/exam_type_delete.html', context)


@role_required(['admin', 'teacher'])
def exam_type_toggle_publish(request, pk):
    """Toggle publication status of an exam"""
    exam_type = get_object_or_404(ExamType, pk=pk)
    exam_type.is_published = not exam_type.is_published
    exam_type.save()
    status = "published" if exam_type.is_published else "unpublished"
    messages.success(request, f'Exam "{exam_type.name}" is now {status}.')
    return redirect('students:exam_type_list')


@role_required(['admin', 'teacher'])
def exam_subject_maxmarks(request, exam_type_id):
    """Manage per-exam maximum marks for each subject.
    Displays all subjects grouped by grade; allows staff to set exam-specific max marks.
    Falls back to Subject.max_marks if no override is saved."""
    exam_type = get_object_or_404(ExamType, pk=exam_type_id)

    # Optional grade filter
    grade_id = request.GET.get('grade_id')
    grade_obj = None
    if grade_id:
        grade_obj = Grade.objects.filter(pk=grade_id).first()

    # Build subject queryset
    subjects_qs = Subject.objects.filter(is_active=True).select_related('grade', 'division', 'section')
    if exam_type.section:
        subjects_qs = subjects_qs.filter(Q(section=exam_type.section) | Q(grade__section=exam_type.section))
    if exam_type.subjects.exists():
        subjects_qs = subjects_qs.filter(id__in=exam_type.subjects.all())
    if grade_obj:
        subjects_qs = subjects_qs.filter(grade=grade_obj)
    subjects = list(subjects_qs.order_by('grade__order', 'grade__name', 'subject_type', 'name'))

    if request.method == 'POST':
        saved = 0
        for subject in Subject.objects.filter(is_active=True):
            max_str = request.POST.get(f'max_marks_{subject.id}', '').strip()
            pass_str = request.POST.get(f'pass_marks_{subject.id}', '').strip()

            val_max = None
            val_pass = None
            if max_str != '':
                try:
                    val_max = int(float(max_str))
                    if val_max <= 0:
                        val_max = None
                except (ValueError, TypeError):
                    val_max = None
            if pass_str != '':
                try:
                    val_pass = int(float(pass_str))
                    if val_pass < 0:
                        val_pass = None
                except (ValueError, TypeError):
                    val_pass = None

            if val_max is None and val_pass is None:
                # Remove override and revert to subject defaults
                ExamSubjectMaxMark.objects.filter(exam_type=exam_type, subject=subject).delete()
                MarkEntry.objects.filter(exam_type=exam_type, subject=subject).update(
                    max_marks=subject.max_marks,
                    pass_marks=subject.pass_marks
                )
            else:
                defaults = {
                    'max_marks': val_max if val_max is not None else subject.max_marks,
                    'pass_marks': val_pass,
                }
                ExamSubjectMaxMark.objects.update_or_create(
                    exam_type=exam_type,
                    subject=subject,
                    defaults=defaults
                )
                MarkEntry.objects.filter(exam_type=exam_type, subject=subject).update(
                    max_marks=defaults['max_marks'],
                    pass_marks=val_pass if val_pass is not None else subject.pass_marks
                )
                saved += 1
        messages.success(request, f'Saved marks configuration for {saved} subject(s) for "{exam_type.name}".')
        redirect_url = reverse('students:exam_subject_maxmarks', args=[exam_type_id])
        if grade_id:
            redirect_url += f'?grade_id={grade_id}'
        return redirect(redirect_url)

    # Build existing overrides lookup
    overrides_max = {}
    overrides_pass = {}
    for esm in ExamSubjectMaxMark.objects.filter(exam_type=exam_type):
        overrides_max[esm.subject_id] = esm.max_marks
        if esm.pass_marks is not None:
            overrides_pass[esm.subject_id] = esm.pass_marks

    # Annotate subjects with their effective max & pass marks
    for s in subjects:
        s.effective_max = overrides_max.get(s.id, s.max_marks)
        s.has_override  = s.id in overrides_max
        s.effective_pass = overrides_pass.get(s.id, s.pass_marks)
        s.has_pass_override = s.id in overrides_pass

    # All available grades (for the filter dropdown)
    grades_qs = Grade.objects.filter(subjects__is_active=True).distinct().order_by('order', 'name')
    if exam_type.section:
        grades_qs = grades_qs.filter(section=exam_type.section)
    grades = list(grades_qs)

    context = {
        'exam_type': exam_type,
        'subjects': subjects,
        'grades': grades,
        'selected_grade': grade_obj,
    }
    return render(request, 'students/exam_subject_maxmarks.html', context)


@role_required(['admin', 'teacher'])
def mark_entry_step1(request):
    """Step 1: Select Exam Type"""
    exam_types = ExamType.objects.all().order_by('order', 'name')
    return render(request, 'students/mark_entry_step1.html', {'exam_types': exam_types})

@role_required(['admin', 'teacher'])
def mark_entry_step2(request, exam_type_id):
    """Step 2: Select Class (Combination of Grade and Division)"""
    exam_type = get_object_or_404(ExamType, id=exam_type_id)
    
    # Get all active students to find unique Grade + Division combinations through Enrollment
    active_year = AcademicYear.objects.filter(is_active=True).first()
    enrollments_query = Enrollment.objects.filter(academic_year=active_year, student__is_active=True).select_related('division', 'grade')
    if exam_type.section:
        enrollments_query = enrollments_query.filter(Q(section=exam_type.section) | Q(grade__section=exam_type.section))
    
    # Extract unique classes from active year
    classes_dict = {}
    for enrollment in enrollments_query:
        grade_obj = enrollment.grade
        div_id = enrollment.division_id
        div_name = enrollment.division.name if enrollment.division else None
        
        if not grade_obj:
            continue
        
        key = f"{grade_obj.id}_{div_id or 'none'}"
        if key not in classes_dict:
            classes_dict[key] = {
                'grade_id': grade_obj.id,
                'grade_name': grade_obj.name,
                'division_id': div_id,
                'division_name': div_name,
                'student_count': 0
            }
        classes_dict[key]['student_count'] += 1

    # Also include grades that belong to the exam section or have active students enrolled in recent academic session
    all_grades = Grade.objects.all()
    if exam_type.section:
        all_grades = all_grades.filter(section=exam_type.section)

    for g in all_grades:
        if any(k.startswith(f"{g.id}_") for k in classes_dict.keys()):
            continue
        fallback_eq = Enrollment.objects.filter(grade=g, student__is_active=True).select_related('division', 'academic_year')
        if fallback_eq.exists():
            latest_ay = fallback_eq.order_by('-academic_year__start_date').first().academic_year
            for enrollment in fallback_eq.filter(academic_year=latest_ay):
                div_id = enrollment.division_id
                div_name = enrollment.division.name if enrollment.division else None
                key = f"{g.id}_{div_id or 'none'}"
                if key not in classes_dict:
                    classes_dict[key] = {
                        'grade_id': g.id,
                        'grade_name': g.name,
                        'division_id': div_id,
                        'division_name': div_name,
                        'student_count': 0
                    }
                classes_dict[key]['student_count'] += 1
        
    # Sort classes logically (numeric grades first, then by division)
    def class_sort_key(c):
        grade_name = c['grade_name']
        grade_val = (0, int(grade_name)) if grade_name.isdigit() else (1, grade_name.lower())
        div_val = c['division_name'].lower() if c['division_name'] else ''
        return (grade_val, div_val)
        
    classes = sorted(classes_dict.values(), key=class_sort_key)
    
    return render(request, 'students/mark_entry_step2.html', {
        'exam_type': exam_type,
        'classes': classes
    })

@role_required(['admin', 'teacher'])
def mark_entry_step3(request, exam_type_id):
    """Step 3: Enter marks for all subjects for the selected class"""
    exam_type = get_object_or_404(ExamType, id=exam_type_id)
    grade_id = request.GET.get('grade_id') # Get grade ID
    division_id = request.GET.get('division_id')
    
    if not grade_id:
        messages.error(request, 'Grade is required.')
        return redirect('students:mark_entry_step2', exam_type_id=exam_type.id)
        
    grade_obj = get_object_or_404(Grade, id=grade_id) # Get Grade object
    
    # Get students for this class via Enrollment
    active_year = AcademicYear.objects.filter(is_active=True).first()
    if not active_year:
        active_year = AcademicYear.objects.order_by('-start_date').first()
    
    enrollments_query = Enrollment.objects.filter(academic_year=active_year, student__is_active=True, grade=grade_obj).select_related('student')
    if exam_type.section:
        enrollments_query = enrollments_query.filter(Q(section=exam_type.section) | Q(grade__section=exam_type.section))
        
    if division_id and division_id != 'None':
        division_obj = Division.objects.filter(id=division_id).first()
        division_name = division_obj.name if division_obj else None
        # Match by division_id, or if multiple divisions share identical name (e.g. across sections)
        if division_obj:
            same_name_div_ids = list(Division.objects.filter(name__iexact=division_obj.name).values_list('id', flat=True))
            enrollments_query = enrollments_query.filter(division_id__in=same_name_div_ids)
        else:
            enrollments_query = enrollments_query.filter(division_id=division_id)
    else:
        enrollments_query = enrollments_query.filter(division__isnull=True)
        division_id = None
        division_name = None
        
    # If no enrollments exist in active academic year for this grade, fallback to the latest academic year with students
    if not enrollments_query.exists():
        fallback_eq = Enrollment.objects.filter(grade=grade_obj, student__is_active=True).select_related('student', 'academic_year')
        if exam_type.section:
            fallback_eq = fallback_eq.filter(Q(section=exam_type.section) | Q(grade__section=exam_type.section))
        if division_id and division_id != 'None':
            division_obj = Division.objects.filter(id=division_id).first()
            if division_obj:
                same_name_div_ids = list(Division.objects.filter(name__iexact=division_obj.name).values_list('id', flat=True))
                fallback_eq = fallback_eq.filter(division_id__in=same_name_div_ids)
            else:
                fallback_eq = fallback_eq.filter(division_id=division_id)
        else:
            fallback_eq = fallback_eq.filter(division__isnull=True)
            
        if fallback_eq.exists():
            latest_ay = fallback_eq.order_by('-academic_year__start_date').first().academic_year
            enrollments_query = fallback_eq.filter(academic_year=latest_ay)
            active_year = latest_ay

    enrollments = list(enrollments_query.order_by('student__last_name', 'student__first_name'))
    students = [e.student for e in enrollments]
    
    if not students:
        messages.error(request, 'No active students found for this class.')
        return redirect('students:mark_entry_step2', exam_type_id=exam_type.id)
        
    # Get subjects for this class
    subjects_query = Subject.objects.filter(is_active=True, grade=grade_obj)
    if exam_type.subjects.exists():
        subjects_query = subjects_query.filter(id__in=exam_type.subjects.all())
    
    # First, filter by the exam's subject_type preference
    if exam_type.subject_type != 'all':
        subjects_query = subjects_query.filter(subject_type=exam_type.subject_type)
        
    # Then filter by division, allowing subjects marked as common (or division=None) across all divisions
    if division_id and division_id != 'None':
        division_obj = Division.objects.filter(id=division_id).first()
        same_name_div_ids = [int(division_id)]
        if division_obj:
            same_name_div_ids = list(Division.objects.filter(name__iexact=division_obj.name).values_list('id', flat=True))

        common_filter = Q(division__isnull=True) | Q(is_common_subject=True)
        if exam_type.subject_type == 'hadiya':
            subjects_query = subjects_query.filter(common_filter | Q(division_id__in=same_name_div_ids))
        elif exam_type.subject_type == 'division':
            subjects_query = subjects_query.filter(Q(division_id__in=same_name_div_ids) | common_filter)
        else:
            subjects_query = subjects_query.filter(
                Q(division_id__in=same_name_div_ids) | common_filter | Q(subject_type='hadiya', division__isnull=True)
            )
    else:
        # If no division selected, show common subjects, hadiya subjects, or subjects with no division
        subjects_query = subjects_query.filter(Q(division__isnull=True) | Q(is_common_subject=True))
        
    all_class_subjects = list(subjects_query.order_by('subject_type', 'name'))
    subjects = all_class_subjects

    # ── Annotate subjects with exam-specific max & pass marks ──────────────────────────
    # Load ExamSubjectMaxMark overrides for this exam, for all subjects in this class
    exam_overrides_max = {}
    exam_overrides_pass = {}
    for esm in ExamSubjectMaxMark.objects.filter(
        exam_type=exam_type,
        subject__in=all_class_subjects
    ):
        exam_overrides_max[esm.subject_id] = esm.max_marks
        if esm.pass_marks is not None:
            exam_overrides_pass[esm.subject_id] = esm.pass_marks

    for s in all_class_subjects:
        s.effective_max_marks = exam_overrides_max.get(s.id, s.max_marks)
        s.effective_pass_marks = exam_overrides_pass.get(s.id, s.pass_marks)
    # ────────────────────────────────────────────────────────────────────────────

    selected_subject_id = request.GET.get('subject_id')
    selected_subject = None
    if selected_subject_id and selected_subject_id != 'all':
        selected_subject = next((s for s in all_class_subjects if str(s.id) == str(selected_subject_id)), None)
        if selected_subject:
            subjects = [selected_subject]
        
    if request.method == 'POST':
        entered_by = request.POST.get('entered_by', '')
        exam_date = request.POST.get('exam_date')
        
        success_count = 0
        
        for student in students:
            for subject in subjects:
                # If subject_id filter is active, only process the selected subject
                if selected_subject and subject != selected_subject:
                    continue
                    
                input_name = f'marks_{student.id}_{subject.id}'
                marks_str = request.POST.get(input_name)
                
                if marks_str is not None and marks_str.strip() != '':
                    clean_str = marks_str.strip().upper()
                    is_absent = False
                    if clean_str in ['A', 'AB', 'ABSENT', 'ABS']:
                        is_absent = True
                        marks_obtained = 0.0
                    else:
                        try:
                            marks_obtained = float(marks_str)
                        except ValueError:
                            continue
                        
                    # Get max marks: form override → exam-specific override → subject default
                    max_marks_input = f'max_marks_{subject.id}'
                    raw_max = request.POST.getlist(max_marks_input)
                    max_marks_str = next((m for m in reversed(raw_max) if m is not None and m.strip() != ''), '')
                    if max_marks_str and max_marks_str.strip():
                        max_marks = float(max_marks_str)
                    else:
                        max_marks = float(subject.effective_max_marks)

                    pass_marks = float(subject.effective_pass_marks) if getattr(subject, 'effective_pass_marks', None) is not None else float(subject.pass_marks)
                        
                    # Find matching enrollment
                    enrollment = next((e for e in enrollments if e.student == student), None)
                    
                    # Update or create
                    MarkEntry.objects.update_or_create(
                        student=student,
                        exam_type=exam_type,
                        subject=subject,
                        defaults={
                            'enrollment': enrollment,
                            'marks_obtained': marks_obtained,
                            'max_marks': max_marks,
                            'pass_marks': pass_marks,
                            'is_absent': is_absent,
                            'exam_date': exam_date if exam_date else None,
                            'entered_by': entered_by,
                        }
                    )
                    success_count += 1
                else:
                    # If field is empty and we are doing subject-wise entry, delete existing mark entry if it exists
                    if selected_subject:
                        MarkEntry.objects.filter(
                            student=student,
                            exam_type=exam_type,
                            subject=subject
                        ).delete()
                        
        messages.success(request, f'Successfully saved {success_count} mark entries.')
        # Redirect back to the same page to show updated data
        redirect_url = f"{reverse('students:mark_entry_step3', args=[exam_type.id])}?grade_id={grade_id}" # Use grade_id
        if division_id:
            redirect_url += f"&division_id={division_id}"
        if selected_subject_id:
            redirect_url += f"&subject_id={selected_subject_id}"
        return redirect(redirect_url)

    # Get existing marks to populate the form
    # Format: existing_marks[student_id][subject_id] = marks_obtained
    existing_marks = {}
    
    mark_entries = MarkEntry.objects.filter(
        exam_type=exam_type,
        student__in=students,
        subject__in=subjects
    )
    
    for entry in mark_entries:
        if entry.student_id not in existing_marks:
            existing_marks[entry.student_id] = {}
        if entry.is_absent:
            existing_marks[entry.student_id][entry.subject_id] = 'AB'
        else:
            val = float(entry.marks_obtained)
            existing_marks[entry.student_id][entry.subject_id] = int(val) if val.is_integer() else val
        
    user_full_name = request.user.get_full_name().strip()
    if not user_full_name and hasattr(request.user, 'profile') and request.user.profile and request.user.profile.student_record:
        user_full_name = request.user.profile.student_record.full_name

    context = {
        'exam_type': exam_type,
        'grade_id': grade_id, # Pass grade ID
        'grade_name': grade_obj.name, # Pass grade name
        'division_id': division_id,
        'division_name': division_name,
        'students': students,
        'subjects': subjects,
        'all_class_subjects': all_class_subjects,
        'selected_subject': selected_subject,
        'existing_marks': existing_marks,
        'default_entered_by': user_full_name,
    }
    return render(request, 'students/mark_entry_step3.html', context)


@role_required(['admin', 'teacher'])
def mark_save_single_ajax(request):
    """AJAX view to auto-save a single student mark entry in real-time as user enters data"""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=405)
        
    student_id = request.POST.get('student_id')
    exam_type_id = request.POST.get('exam_type_id')
    subject_id = request.POST.get('subject_id')
    marks_str = request.POST.get('marks_obtained', '')
    max_marks_str = request.POST.get('max_marks', '')
    exam_date = request.POST.get('exam_date')
    entered_by = request.POST.get('entered_by', '').strip()

    if not student_id or not exam_type_id or not subject_id:
        return JsonResponse({'status': 'error', 'message': 'Missing required parameters'}, status=400)

    try:
        student = Student.objects.get(id=student_id)
        exam_type = ExamType.objects.get(id=exam_type_id)
        subject = Subject.objects.get(id=subject_id)
    except (Student.DoesNotExist, ExamType.DoesNotExist, Subject.DoesNotExist) as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=404)

    # Empty marks string means delete entry if it exists
    if marks_str is None or str(marks_str).strip() == '':
        deleted_count, _ = MarkEntry.objects.filter(
            student=student,
            exam_type=exam_type,
            subject=subject
        ).delete()
        return JsonResponse({
            'status': 'success', 
            'action': 'deleted', 
            'deleted': deleted_count > 0,
            'student_name': student.full_name,
            'subject_name': subject.name
        })

    clean_str = str(marks_str).strip().upper()
    is_absent = False
    if clean_str in ['A', 'AB', 'ABSENT', 'ABS']:
        is_absent = True
        marks_obtained = 0.0
    else:
        try:
            marks_obtained = float(marks_str)
        except (ValueError, TypeError):
            return JsonResponse({'status': 'error', 'message': 'Invalid mark value. Enter numeric marks or "A" for Absent.'}, status=400)

    # Determine max_marks & pass_marks
    override = ExamSubjectMaxMark.objects.filter(exam_type=exam_type, subject=subject).first()
    if max_marks_str and str(max_marks_str).strip():
        try:
            max_marks = float(max_marks_str)
        except (ValueError, TypeError):
            max_marks = float(override.max_marks) if override else float(subject.max_marks)
    else:
        max_marks = float(override.max_marks) if override else float(subject.max_marks)

    pass_marks_str = request.POST.get('pass_marks', '')
    if pass_marks_str and str(pass_marks_str).strip():
        try:
            pass_marks = float(pass_marks_str)
        except (ValueError, TypeError):
            pass_marks = float(override.pass_marks) if (override and override.pass_marks is not None) else float(subject.pass_marks)
    else:
        pass_marks = float(override.pass_marks) if (override and override.pass_marks is not None) else float(subject.pass_marks)

    # Active year and enrollment
    active_year = AcademicYear.objects.filter(is_active=True).first()
    if not active_year:
        active_year = AcademicYear.objects.order_by('-start_date').first()

    enrollment = Enrollment.objects.filter(student=student, academic_year=active_year).first()
    if not enrollment:
        enrollment = student.current_enrollment or Enrollment.objects.filter(student=student).order_by('-academic_year__start_date').first()

    if not entered_by:
        entered_by = request.user.get_full_name().strip()
        if not entered_by and hasattr(request.user, 'profile') and request.user.profile and request.user.profile.student_record:
            entered_by = request.user.profile.student_record.full_name

    mark_entry, created = MarkEntry.objects.update_or_create(
        student=student,
        exam_type=exam_type,
        subject=subject,
        defaults={
            'enrollment': enrollment,
            'marks_obtained': marks_obtained,
            'max_marks': max_marks,
            'pass_marks': pass_marks,
            'is_absent': is_absent,
            'exam_date': exam_date if exam_date else None,
            'entered_by': entered_by,
        }
    )

    m_val = float(mark_entry.marks_obtained)
    max_val = float(mark_entry.max_marks)
    pass_val = float(mark_entry.pass_marks)
    return JsonResponse({
        'status': 'success',
        'action': 'saved' if not created else 'created',
        'mark_id': mark_entry.id,
        'student_name': student.full_name,
        'subject_name': subject.name,
        'marks_obtained': 'AB' if mark_entry.is_absent else (int(m_val) if m_val.is_integer() else m_val),
        'max_marks': int(max_val) if max_val.is_integer() else max_val,
        'pass_marks': int(pass_val) if pass_val.is_integer() else pass_val,
        'percentage': round(float(mark_entry.percentage), 1),
        'grade_letter': mark_entry.grade_letter,
        'is_passed': mark_entry.is_passed,
        'is_absent': mark_entry.is_absent,
    })


@role_required(['admin', 'teacher'])
def mark_bulk_import_template(request, exam_type_id):
    """Download an Excel template for bulk mark entry prefilled with students and subjects"""
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    from django.http import HttpResponse
    
    exam_type = get_object_or_404(ExamType, id=exam_type_id)
    grade_id = request.GET.get('grade_id')
    division_id = request.GET.get('division_id')
    subject_id = request.GET.get('subject_id')
    
    if not grade_id:
        messages.error(request, 'Grade is required.')
        return redirect('students:mark_entry_step2', exam_type_id=exam_type.id)
        
    grade_obj = get_object_or_404(Grade, id=grade_id)
    division_obj = None
    division_name = "None"
    division_id_str = "none"
    if division_id and division_id != 'None':
        division_obj = get_object_or_404(Division, id=division_id)
        division_name = division_obj.name
        division_id_str = str(division_obj.id)
        
    # Get students for this class via Enrollment
    active_year = AcademicYear.objects.filter(is_active=True).first()
    enrollments_query = Enrollment.objects.filter(academic_year=active_year, student__is_active=True, grade=grade_obj).select_related('student')
    if exam_type.section:
        enrollments_query = enrollments_query.filter(section=exam_type.section)
        
    if division_obj:
        enrollments_query = enrollments_query.filter(division=division_obj)
    else:
        enrollments_query = enrollments_query.filter(division__isnull=True)
        
    enrollments = list(enrollments_query.order_by('student__last_name', 'student__first_name'))
    
    # Get subjects for this class
    subjects_query = Subject.objects.filter(is_active=True, grade=grade_obj)
    if exam_type.subjects.exists():
        subjects_query = subjects_query.filter(id__in=exam_type.subjects.all())
    if exam_type.subject_type != 'all':
        subjects_query = subjects_query.filter(subject_type=exam_type.subject_type)
        
    if division_obj:
        same_name_div_ids = list(Division.objects.filter(name__iexact=division_obj.name).values_list('id', flat=True))
        common_filter = Q(division__isnull=True) | Q(is_common_subject=True)
        if exam_type.subject_type == 'hadiya':
            subjects_query = subjects_query.filter(common_filter | Q(division_id__in=same_name_div_ids))
        elif exam_type.subject_type == 'division':
            subjects_query = subjects_query.filter(Q(division_id__in=same_name_div_ids) | common_filter)
        else:
            subjects_query = subjects_query.filter(
                Q(division_id__in=same_name_div_ids) | common_filter | Q(subject_type='hadiya', division__isnull=True)
            )
    else:
        subjects_query = subjects_query.filter(Q(division__isnull=True) | Q(is_common_subject=True))
        
    subjects = list(subjects_query.order_by('subject_type', 'name'))
    
    # Optional subject wise filter
    selected_subject = None
    if subject_id and subject_id != 'all':
        try:
            subject_id_int = int(subject_id)
            selected_subject = next((s for s in subjects if s.id == subject_id_int), None)
            if selected_subject:
                subjects = [selected_subject]
        except (ValueError, TypeError):
            pass

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Marks Entry"
    
    # Write metadata
    ws.cell(row=1, column=1, value=f"Exam: {exam_type.name} (ID: {exam_type.id})")
    ws.cell(row=2, column=1, value=f"Grade: {grade_obj.name} (ID: {grade_obj.id})")
    ws.cell(row=3, column=1, value=f"Division: {division_name} (ID: {division_id_str})")
    
    # Style metadata
    meta_font = Font(name="Arial", size=10, italic=True, color="555555")
    for r in range(1, 4):
        ws.cell(row=r, column=1).font = meta_font
        
    # Write headers
    headers = ["Register Number", "Student Name"]
    for sub in subjects:
        headers.append(f"{sub.name} (Max: {sub.max_marks}) (ID: {sub.id})")
        
    # Style headers row
    header_fill = PatternFill(start_color="2C3E50", end_color="2C3E50", fill_type="solid")
    header_font = Font(name="Arial", size=11, bold=True, color="FFFFFF")
    
    for col_idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=5, column=col_idx, value=header)
        cell.fill = header_fill
        cell.font = header_font
        
    # Prepopulate student list
    data_font = Font(name="Arial", size=11)
    for row_idx, enrollment in enumerate(enrollments, start=6):
        student = enrollment.student
        ws.cell(row=row_idx, column=1, value=student.student_id).font = data_font
        ws.cell(row=row_idx, column=2, value=student.full_name).font = data_font
        
        # Load existing marks
        for col_idx, sub in enumerate(subjects, start=3):
            # check if mark entry exists
            mark_entry = MarkEntry.objects.filter(student=student, exam_type=exam_type, subject=sub).first()
            if mark_entry:
                ws.cell(row=row_idx, column=col_idx, value=float(mark_entry.marks_obtained)).font = data_font
            else:
                ws.cell(row=row_idx, column=col_idx).font = data_font

    # Adjust widths
    ws.column_dimensions['A'].width = 18
    ws.column_dimensions['B'].width = 25
    for col_idx in range(3, len(headers) + 1):
        col_letter = get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = 22
        
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    filename = f"marks_template_{exam_type.name.replace(' ', '_')}_{grade_obj.name.replace(' ', '_')}"
    if division_obj:
        filename += f"_{division_obj.name.replace(' ', '_')}"
    if selected_subject:
        filename += f"_{selected_subject.name.replace(' ', '_')}"
    filename += ".xlsx"
    
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    wb.save(response)
    return response


@role_required(['admin', 'teacher'])
def mark_bulk_import(request, exam_type_id):
    """Import marks from Excel template"""
    import openpyxl
    import re
    from django.core.exceptions import ValidationError
    
    exam_type = get_object_or_404(ExamType, id=exam_type_id)
    grade_id = request.GET.get('grade_id')
    division_id = request.GET.get('division_id')
    subject_id = request.GET.get('subject_id')
    
    if not grade_id:
        messages.error(request, 'Grade is required.')
        return redirect('students:mark_entry_step1')
        
    grade_obj = get_object_or_404(Grade, id=grade_id)
    division_obj = None
    if division_id and division_id != 'None':
        division_obj = get_object_or_404(Division, id=division_id)
        
    if request.method == 'POST':
        if 'excel_file' not in request.FILES:
            messages.error(request, 'Please select an Excel file.')
            redirect_url = f"{reverse('students:mark_entry_step3', args=[exam_type.id])}?grade_id={grade_id}"
            if division_id:
                redirect_url += f"&division_id={division_id}"
            return redirect(redirect_url)
            
        excel_file = request.FILES['excel_file']
        
        try:
            wb = openpyxl.load_workbook(excel_file, data_only=True)
            ws = wb.active
            
            # 1. Parse and Validate Metadata
            exam_meta = str(ws.cell(row=1, column=1).value or '')
            grade_meta = str(ws.cell(row=2, column=1).value or '')
            div_meta = str(ws.cell(row=3, column=1).value or '')
            
            # Extract IDs from metadata
            exam_id_match = re.search(r'\(ID:\s*(\d+)\)', exam_meta)
            grade_id_match = re.search(r'\(ID:\s*(\d+)\)', grade_meta)
            div_id_match = re.search(r'\(ID:\s*([a-zA-Z0-9_]+)\)', div_meta)
            
            if not exam_id_match or not grade_id_match or not div_id_match:
                messages.error(request, 'Invalid template format. Metadata rows 1-3 are missing or corrupted.')
                raise ValidationError('Metadata parsing failed')
                
            parsed_exam_id = int(exam_id_match.group(1))
            parsed_grade_id = int(grade_id_match.group(1))
            parsed_div_id_str = div_id_match.group(1)
            
            if parsed_exam_id != exam_type.id:
                messages.error(request, f'Template exam ID ({parsed_exam_id}) does not match current exam ({exam_type.name}).')
                raise ValidationError('Exam mismatch')
                
            if parsed_grade_id != grade_obj.id:
                messages.error(request, f'Template grade ID ({parsed_grade_id}) does not match selected grade ({grade_obj.name}).')
                raise ValidationError('Grade mismatch')
                
            # Check division
            if division_obj and str(division_obj.id) != parsed_div_id_str:
                messages.error(request, f'Template division ID ({parsed_div_id_str}) does not match selected division ({division_obj.name}).')
                raise ValidationError('Division mismatch')
            elif not division_obj and parsed_div_id_str != 'none':
                messages.error(request, f'Template division mismatch. Expected no division but found ID: {parsed_div_id_str}.')
                raise ValidationError('Division mismatch')
                
            # 2. Parse Headers to find subjects
            headers = []
            col = 1
            while True:
                val = ws.cell(row=5, column=col).value
                if val is None:
                    break
                headers.append((col, str(val).strip()))
                col += 1
                
            if len(headers) < 2 or headers[0][1] != 'Register Number' or headers[1][1] != 'Student Name':
                messages.error(request, 'Template header format mismatch. First columns must be "Register Number" and "Student Name".')
                raise ValidationError('Header mismatch')
                
            subject_cols = []
            for col_idx, header_text in headers[2:]:
                sub_id_match = re.search(r'\(ID:\s*(\d+)\)', header_text)
                if sub_id_match:
                    sub_id = int(sub_id_match.group(1))
                    try:
                        subject = Subject.objects.get(id=sub_id, grade=grade_obj)
                        subject_cols.append((col_idx, subject))
                    except Subject.DoesNotExist:
                        pass # Ignore or warning
                        
            if not subject_cols:
                messages.error(request, 'No valid subjects found in Excel template columns.')
                raise ValidationError('No subjects')
                
            # 3. Process Student Rows
            active_year = AcademicYear.objects.filter(is_active=True).first()
            if not active_year:
                active_year = AcademicYear.objects.order_by('-start_date').first()
            success_count = 0
            row_idx = 6
            while True:
                student_id = ws.cell(row=row_idx, column=1).value
                if student_id is None:
                    break
                student_id = str(student_id).strip()
                if not student_id:
                    row_idx += 1
                    continue
                    
                # Verify student and enrollment
                try:
                    student = Student.objects.get(student_id=student_id, is_active=True)
                    enrollment = Enrollment.objects.filter(
                        student=student, 
                        academic_year=active_year, 
                        grade=grade_obj
                    ).first()
                    
                    if not enrollment:
                        # Skip or report error
                        row_idx += 1
                        continue
                        
                    # Import marks for this student
                    for col_idx, subject in subject_cols:
                        mark_val = ws.cell(row=row_idx, column=col_idx).value
                        
                        if mark_val is not None and str(mark_val).strip() != '':
                            try:
                                marks_obtained = float(mark_val)
                                max_marks = float(subject.max_marks)
                                
                                MarkEntry.objects.update_or_create(
                                    student=student,
                                    exam_type=exam_type,
                                    subject=subject,
                                    defaults={
                                        'enrollment': enrollment,
                                        'marks_obtained': marks_obtained,
                                        'max_marks': max_marks,
                                        'entered_by': request.user.username,
                                    }
                                )
                                success_count += 1
                            except ValueError:
                                pass # Skip invalid numeric marks
                        else:
                            # If we are doing single subject entry (subject_id query parameter set)
                            # and the mark is empty, delete the existing mark entry
                            if subject_id and subject_id != 'all':
                                MarkEntry.objects.filter(
                                    student=student,
                                    exam_type=exam_type,
                                    subject=subject
                                ).delete()
                                
                except Student.DoesNotExist:
                    pass # Skip invalid students
                    
                row_idx += 1
                
            messages.success(request, f'Excel upload processed successfully. Saved/updated {success_count} mark entries.')
            
        except Exception as e:
            if not messages.get_messages(request):
                messages.error(request, f'Error reading or importing Excel file: {str(e)}')
                
    redirect_url = f"{reverse('students:mark_entry_step3', args=[exam_type.id])}?grade_id={grade_id}"
    if division_id:
        redirect_url += f"&division_id={division_id}"
    if subject_id:
        redirect_url += f"&subject_id={subject_id}"
    return redirect(redirect_url)


from collections import defaultdict
from django.shortcuts import render
from .models import MarkEntry


from django.shortcuts import render
from .models import ExamType, Division

@role_required(['admin', 'teacher'])
def mark_entry_list(request):
    context = {
        'exam_types': ExamType.objects.select_related('section').all(),
        'sections': Section.objects.all().order_by('order', 'name'),
        'divisions': Division.objects.all(),
        'grades': Grade.objects.all().order_by('order', 'name'), # Pass Grade objects
    }
    return render(request, 'students/mark_entry_classwise.html', context)

from collections import defaultdict
from django.http import JsonResponse
from django.template.loader import render_to_string
from .models import MarkEntry


@role_required(['admin', 'teacher'])
def mark_entry_classwise_data(request):
    """
    AJAX view:
    Returns class-wise mark tables with ranking
    """
    try:
        mark_entries = MarkEntry.objects.select_related(
            'student',
            'enrollment',
            'enrollment__section',
            'enrollment__division',
            'enrollment__grade',
            'exam_type',
            'subject',
        )

        # -------------------------
        # Filters (no reload)
        # -------------------------
        exam_type = request.GET.get('exam_type')
        section = request.GET.get('section')
        grade_id = request.GET.get('grade')
        division = request.GET.get('division')

        if exam_type:
            mark_entries = mark_entries.filter(exam_type_id=exam_type)
        if section:
            mark_entries = mark_entries.filter(enrollment__section_id=section)
        if grade_id:
            mark_entries = mark_entries.filter(enrollment__grade_id=grade_id)
        if division:
            mark_entries = mark_entries.filter(enrollment__division_id=division)

        # -------------------------
        # Group entries class-wise
        # -------------------------
        grouped = defaultdict(list)

        for entry in mark_entries:
            if not entry.student or not entry.exam_type or not entry.subject:
                continue
            key = (
                entry.enrollment.section.name if entry.enrollment and entry.enrollment.section else "-",
                entry.enrollment.grade.name if entry.enrollment and entry.enrollment.grade else '-',
                entry.enrollment.division.name if entry.enrollment and entry.enrollment.division else "-",
                entry.exam_type.name,
            )
            grouped[key].append(entry)

        class_tables = []

        # -------------------------
        # Build tables
        # -------------------------
        overrides_max = {
            (esm.exam_type_id, esm.subject_id): esm.max_marks
            for esm in ExamSubjectMaxMark.objects.all()
        }
        overrides_pass = {
            (esm.exam_type_id, esm.subject_id): esm.pass_marks
            for esm in ExamSubjectMaxMark.objects.filter(pass_marks__isnull=False)
        }

        for (sec, cls, div, exam), entries in grouped.items():

            # Collect subjects (ordered, unique)
            subjects = []
            for e in entries:
                if e.subject and e.subject.name and e.subject.name not in subjects:
                    subjects.append(e.subject.name)

            # Collect students
            students = {}

            for e in entries:
                if not e.student:
                    continue
                sid = e.student.id
                if sid not in students:
                    students[sid] = {
                        'name': e.student.full_name,
                        'marks': [
                            {'marks': '-', 'grade': 'F', 'is_fail': True}
                            for _ in subjects
                        ],
                        'total': 0.0,
                        'fail_count': len(subjects),  # assume fail until proven pass
                    }

            # Fill marks
            for e in entries:
                if not e.student or e.student.id not in students or not e.subject or not e.subject.name:
                    continue
                if e.subject.name not in subjects:
                    continue
                student = students[e.student.id]
                subject_index = subjects.index(e.subject.name)

                # Attach dynamic overrides
                ov_m = overrides_max.get((e.exam_type_id, e.subject_id))
                if ov_m is not None and ov_m > 0:
                    e.max_marks = ov_m
                elif e.subject and e.subject.max_marks:
                    e.max_marks = e.subject.max_marks

                ov_p = overrides_pass.get((e.exam_type_id, e.subject_id))
                if ov_p is not None and ov_p >= 0:
                    e.pass_marks = ov_p
                elif e.subject and e.subject.pass_marks is not None:
                    e.pass_marks = e.subject.pass_marks

                if getattr(e, 'is_absent', False) or str(e.grade_letter).strip().upper() == 'AB':
                    student['marks'][subject_index] = {
                        'marks': 'AB',
                        'grade': 'AB',
                        'is_fail': True,
                    }
                else:
                    try:
                        m_val = float(e.marks_obtained) if e.marks_obtained is not None else 0.0
                    except (ValueError, TypeError):
                        m_val = 0.0

                    is_fail = (not e.is_passed) or (str(e.grade_letter).strip().upper() == 'F')

                    student['marks'][subject_index] = {
                        'marks': int(m_val) if m_val.is_integer() else round(m_val, 2),
                        'grade': 'F' if is_fail else (e.grade_letter if e.grade_letter else '-'),
                        'is_fail': is_fail,
                    }
                    student['total'] += m_val
                    if not is_fail:
                        student['fail_count'] -= 1

            # Clean total formatting
            for st in students.values():
                t = st['total']
                st['total'] = int(t) if isinstance(t, float) and t.is_integer() else round(t, 2)

            # -------------------------
            # Rank calculation
            # -------------------------
            sorted_students = sorted(
                students.values(),
                key=lambda x: (
                    x['fail_count'],   # fewer fails first
                    -x['total']        # higher marks next
                )
            )

            prev_key = None
            current_rank = 0

            for index, st in enumerate(sorted_students):
                current_key = (st['fail_count'], st['total'])

                if prev_key is None or current_key != prev_key:
                    current_rank = index + 1

                st['rank'] = current_rank
                prev_key = current_key

            # -------------------------
            # Subject-wise averages
            # -------------------------
            subject_totals = [0.0] * len(subjects)
            subject_counts = [0] * len(subjects)

            for st in sorted_students:
                for i, m in enumerate(st['marks']):
                    if isinstance(m.get('marks'), (int, float)):
                        subject_totals[i] += m['marks']
                        subject_counts[i] += 1

            subject_averages = [
                round(subject_totals[i] / subject_counts[i], 2) if subject_counts[i] > 0 else 0
                for i in range(len(subjects))
            ]

            # -------------------------
            # Final table object
            # -------------------------
            class_tables.append({
                'section': sec,
                'grade': cls,
                'division': div,
                'exam_type': exam,
                'subjects': subjects,
                'students': sorted_students,
                'subject_averages': subject_averages,
            })

        # -------------------------
        # Render partial HTML
        # -------------------------
        html = render_to_string(
            'students/partials/classwise_tables.html',
            {'class_tables': class_tables},
            request=request
        )

        return JsonResponse({'status': 'success', 'html': html})

    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse({'status': 'error', 'message': str(e), 'html': ''}, status=500)


def get_dynamic_student_progress(student, exam_type=None, academic_year=None):
    """
    Dynamically fetches and calculates a student's progress report from entered MarkEntry records.
    No manual report generation step required. Fetches all entered marks across subjects.
    """
    if not academic_year:
        active_year = AcademicYear.objects.filter(is_active=True).first()
        academic_year = active_year if active_year else AcademicYear.objects.order_by('-start_date').first()

    enrollment = Enrollment.objects.filter(student=student, academic_year=academic_year).select_related('grade', 'division', 'section', 'academic_year').first()
    if not enrollment:
        enrollment = Enrollment.objects.filter(student=student).select_related('grade', 'division', 'section', 'academic_year').order_by('-academic_year__start_date').first()

    # Query all mark entries for this student
    mark_entries_qs = MarkEntry.objects.filter(student=student).select_related('subject', 'exam_type')

    if exam_type and exam_type != 'all':
        filtered_qs = mark_entries_qs.filter(exam_type=exam_type)
        # If student has marks under this specific exam type, use them;
        # otherwise if empty, fallback to all student entries so no marks are hidden!
        if filtered_qs.exists():
            mark_entries_qs = filtered_qs
    else:
        if not exam_type:
            exam_type = ExamType.objects.first()

    # Build overrides lookup from ExamSubjectMaxMark
    overrides_qs = ExamSubjectMaxMark.objects.all()
    if exam_type and exam_type != 'all':
        overrides_qs = overrides_qs.filter(exam_type=exam_type)
    overrides_max = {
        (esm.exam_type_id, esm.subject_id): esm.max_marks
        for esm in overrides_qs
    }
    overrides_pass = {
        (esm.exam_type_id, esm.subject_id): esm.pass_marks
        for esm in overrides_qs if esm.pass_marks is not None
    }

    # Consolidate latest mark entry per subject so both Hadiya & Division subjects appear
    entries_by_subject = {}
    for entry in mark_entries_qs.order_by('subject__subject_type', 'subject__name', '-updated_at'):
        if entry.subject_id not in entries_by_subject:
            # Apply overridden maximum mark if configured
            ov_max = overrides_max.get((entry.exam_type_id, entry.subject_id))
            if ov_max is not None and ov_max > 0:
                entry.max_marks = ov_max
            elif entry.subject and entry.subject.max_marks:
                entry.max_marks = entry.subject.max_marks

            # Apply overridden passing mark if configured
            ov_pass = overrides_pass.get((entry.exam_type_id, entry.subject_id))
            if ov_pass is not None and ov_pass >= 0:
                entry.pass_marks = ov_pass
            elif entry.subject and entry.subject.pass_marks is not None:
                entry.pass_marks = entry.subject.pass_marks

            entries_by_subject[entry.subject_id] = entry

    mark_entries = list(entries_by_subject.values())

    total_marks = sum(entry.marks_obtained for entry in mark_entries if not entry.is_absent)
    total_max = sum(entry.max_marks for entry in mark_entries)
    total_pass = sum(entry.pass_marks for entry in mark_entries if entry.pass_marks)
    percentage = (total_marks / total_max * 100) if total_max > 0 else 0

    passed_count = sum(1 for entry in mark_entries if entry.is_passed)
    failed_count = sum(1 for entry in mark_entries if not entry.is_passed)
    all_passed = (failed_count == 0) and len(mark_entries) > 0

    if not all_passed and len(mark_entries) > 0:
        overall_result = 'FAILED'
    elif all_passed:
        overall_result = 'PASSED'
    else:
        overall_result = '-'

    if percentage >= 90:
        grade_letter = 'A+'
    elif percentage >= 80:
        grade_letter = 'A'
    elif percentage >= 70:
        grade_letter = 'B+'
    elif percentage >= 60:
        grade_letter = 'B'
    elif percentage >= 50:
        grade_letter = 'C+'
    elif percentage >= 40:
        grade_letter = 'C'
    else:
        grade_letter = 'F'

    if not all_passed and len(mark_entries) > 0:
        grade_letter = 'F'

    hadiya_subjects = [entry for entry in mark_entries if entry.subject and entry.subject.subject_type == 'hadiya']
    division_subjects = [entry for entry in mark_entries if entry.subject and entry.subject.subject_type == 'division']

    has_marks = len(mark_entries) > 0

    return {
        'student': student,
        'enrollment': enrollment,
        'exam_type': exam_type,
        'academic_year': enrollment.academic_year if enrollment else academic_year,
        'mark_entries': mark_entries,
        'all_subjects': mark_entries,
        'has_marks': has_marks,
        'total_marks_obtained': total_marks,
        'total_max_marks': total_max,
        'total_pass_marks': total_pass,
        'passed_count': passed_count,
        'failed_count': failed_count,
        'all_passed': all_passed,
        'overall_result': overall_result,
        'overall_percentage': percentage,
        'overall_grade': grade_letter if has_marks else '-',
        'hadiya_subjects': hadiya_subjects,
        'division_subjects': division_subjects,
        'pk': student.id,
    }


def progress_report(request):
    """View live progress reports for students computed directly from entered marks"""
    student_id = request.GET.get('student_id')
    exam_type_id = request.GET.get('exam_type')
    section_id = request.GET.get('section')
    grade_id = request.GET.get('grade')
    division_id = request.GET.get('division')
    academic_year_name = request.GET.get('academic_year', '')

    is_student = hasattr(request.user, 'profile') and request.user.profile.role == 'student'
    if is_student:
        if not request.user.profile.student_record:
            messages.error(request, "Student record not found.")
            return redirect('students:home')
        student_id = request.user.profile.student_record.student_id

    active_year = AcademicYear.objects.filter(is_active=True).first()
    if not active_year:
        active_year = AcademicYear.objects.order_by('-start_date').first()

    if academic_year_name:
        year_obj = AcademicYear.objects.filter(name=academic_year_name).first()
        if year_obj:
            active_year = year_obj

    enrollments_query = Enrollment.objects.filter(academic_year=active_year, student__is_active=True).select_related('student', 'grade', 'division', 'section')

    if student_id:
        enrollments_query = enrollments_query.filter(
            Q(student__student_id__icontains=student_id) |
            Q(student__first_name__icontains=student_id) |
            Q(student__last_name__icontains=student_id)
        )
    if section_id:
        enrollments_query = enrollments_query.filter(section_id=section_id)
    if grade_id:
        enrollments_query = enrollments_query.filter(grade_id=grade_id)
    if division_id:
        enrollments_query = enrollments_query.filter(division_id=division_id)

    if is_student:
        enrollments_query = enrollments_query.filter(student=request.user.profile.student_record)

    enrollments = enrollments_query.order_by('grade__order', 'grade__name', 'division__name', 'student__first_name')

    if exam_type_id and exam_type_id != 'all':
        selected_exam_type = ExamType.objects.filter(id=exam_type_id).first()
    else:
        selected_exam_type = None

    if is_student and selected_exam_type and not selected_exam_type.is_published:
        reports = []
    else:
        reports = []
        for enrollment in enrollments:
            report_data = get_dynamic_student_progress(enrollment.student, selected_exam_type, active_year)
            reports.append(report_data)

    exam_types = ExamType.objects.all()
    divisions = Division.objects.all()
    sections = Section.objects.all().order_by('order', 'name')
    all_grades = Grade.objects.all().order_by('order', 'name')

    context = {
        'reports': reports,
        'selected_exam_type': selected_exam_type,
        'exam_types': exam_types,
        'divisions': divisions,
        'grades': all_grades,
        'sections': sections,
        'academic_years': AcademicYear.objects.order_by('-start_date'),
        'active_year': active_year,
        'current_filters': {
            'student_id': student_id or '',
            'exam_type': str(selected_exam_type.id) if selected_exam_type else (exam_type_id or 'all'),
            'section': section_id or '',
            'grade': grade_id or '',
            'division': division_id or '',
            'academic_year': active_year.name if active_year else '',
        }
    }
    return render(request, 'students/progress_report.html', context)


@role_required(['admin', 'teacher', 'student'])
def progress_report_detail(request, pk):
    """View detailed dynamic progress report for a student"""
    if Student.objects.filter(pk=pk).exists():
        student = Student.objects.get(pk=pk)
    elif ProgressReport.objects.filter(pk=pk).exists():
        report_obj = ProgressReport.objects.get(pk=pk)
        student = report_obj.student
    else:
        student = get_object_or_404(Student, pk=pk)

    exam_type_id = request.GET.get('exam_type')
    if exam_type_id and exam_type_id != 'all':
        exam_type = ExamType.objects.filter(id=exam_type_id).first()
    elif 'report_obj' in locals() and report_obj.exam_type:
        exam_type = report_obj.exam_type
    else:
        exam_type = None

    if hasattr(request.user, 'profile') and request.user.profile.role == 'student':
        if exam_type and not exam_type.is_published:
            messages.error(request, "Results for this exam have not been published yet.")
            return redirect('students:home')
        if not request.user.profile.student_record or request.user.profile.student_record != student:
            messages.error(request, "You do not have permission to view other students' progress reports.")
            return redirect('students:home')

    report = get_dynamic_student_progress(student, exam_type)

    context = {
        'report': report,
        'hadiya_subjects': report['hadiya_subjects'],
        'division_subjects': report['division_subjects'],
        'all_subjects': report['mark_entries'],
    }
    return render(request, 'students/progress_report_detail.html', context)

@login_required
def student_profile(request, pk):
    """View a student's full profile (read-only)"""
    student = get_object_or_404(Student, id=pk)
    
    # Ensure students can only view their own profile, unless they are staff/admin
    if hasattr(request.user, 'profile') and request.user.profile.role == 'student':
        if not hasattr(request.user.profile, 'student_record') or request.user.profile.student_record != student:
            messages.error(request, 'You do not have permission to view this profile.')
            return redirect('students:home')
            
    # Get active components
    active_year = AcademicYear.objects.filter(is_active=True).first()
    enrollment = student.enrollments.filter(academic_year=active_year).first()
    
    # If no active enrollment found, just get the most recent one
    if not enrollment and student.enrollments.exists():
        enrollment = student.enrollments.order_by('-academic_year__start_date').first()
        
    # Get today's daily attendance & holiday
    today = date.today()
    today_attendance = Attendance.objects.filter(student=student, date=today, attendance_type='daily').first()
    today_status = today_attendance.status if today_attendance else 'not_marked'
    
    st_grade = enrollment.grade if enrollment else student.grade
    if st_grade:
        today_holiday = Holiday.objects.filter(date=today).filter(Q(grades__isnull=True) | Q(grades=st_grade)).first()
    else:
        today_holiday = Holiday.objects.filter(date=today).filter(grades__isnull=True).first()

    # Determine effective session start date for this student's class
    grade_obj = enrollment.grade if enrollment else st_grade
    if grade_obj and grade_obj.session_start_date:
        session_start = grade_obj.session_start_date
    elif active_year and active_year.start_date:
        session_start = active_year.start_date
    else:
        session_start = None

    # Monthly attendance
    import calendar
    latest_att = Attendance.objects.filter(student=student).order_by('-date').first()
    default_month = latest_att.date.month if latest_att else today.month
    default_year = latest_att.date.year if latest_att else today.year

    try:
        current_month = int(request.GET.get('month', default_month))
        curr_year = int(request.GET.get('year', default_year))
        if not (1 <= current_month <= 12):
            current_month = default_month
        if not (1900 <= curr_year <= 2100):
            curr_year = default_year
    except (ValueError, TypeError):
        current_month = default_month
        curr_year = default_year

    monthly_att = Attendance.objects.filter(
        student=student, 
        date__year=curr_year, 
        date__month=current_month
    )
    m_start = date(curr_year, current_month, 1)
    m_end = date(curr_year, current_month, calendar.monthrange(curr_year, current_month)[1])
    m_holidays = get_holiday_dates(m_start, m_end, grade=grade_obj)
    
    monthly_att_stats = monthly_att.exclude(date__in=m_holidays, status='absent')
    monthly_total = monthly_att_stats.count()
    monthly_present = monthly_att_stats.filter(status='present').count()
    monthly_attended = monthly_att_stats.filter(status__in=['present', 'late', 'excused']).count()
    attendance_monthly_percentage = round((monthly_attended / monthly_total * 100), 2) if monthly_total > 0 else 0
    current_month_name = date(curr_year, current_month, 1).strftime('%B %Y')

    # Dropdown choices
    months_choices = [(i, calendar.month_name[i]) for i in range(1, 13)]
    # Populate years based on student's actual attendance records or recent years
    existing_att_years = set(Attendance.objects.filter(student=student).values_list('date__year', flat=True))
    existing_att_years.update([today.year - 1, today.year, today.year + 1, curr_year])
    years_choices = sorted(list(existing_att_years))

    # Build calendar weeks matrix for the selected month
    cal_obj = calendar.Calendar(firstweekday=6)  # Sunday first
    cal_days_matrix = cal_obj.monthdays2calendar(curr_year, current_month)
    att_by_date = {att.date: att.status for att in monthly_att}
    holidays_in_month = set(Holiday.objects.filter(
        date__gte=m_start, date__lte=m_end
    ).filter(
        Q(grades__isnull=True) | (Q(grades=st_grade) if st_grade else Q())
    ).values_list('date', flat=True))

    calendar_weeks = []
    for week in cal_days_matrix:
        week_days = []
        for day_num, weekday in week:
            if day_num == 0:
                week_days.append({
                    'day': None,
                    'weekday': weekday,
                    'in_month': False,
                    'is_today': False,
                    'status': None,
                })
            else:
                day_date = date(curr_year, current_month, day_num)
                is_today = (day_date == today)
                if day_date in holidays_in_month:
                    day_status = 'holiday'
                elif day_date in att_by_date:
                    day_status = att_by_date[day_date]
                else:
                    day_status = None

                week_days.append({
                    'day': day_num,
                    'date': day_date,
                    'weekday': weekday,
                    'in_month': True,
                    'is_today': is_today,
                    'status': day_status,
                })
        calendar_weeks.append(week_days)

    # Attendance logs (recent records for this student)
    recent_attendances = Attendance.objects.filter(student=student).order_by('-date')[:15]
    
    # Yearly attendance (Total attendance status of this academic year or full recorded year)
    yearly_att = Attendance.objects.filter(student=student)
    if session_start:
        yearly_att = yearly_att.filter(date__gte=session_start)
    if active_year and active_year.end_date:
        yearly_att = yearly_att.filter(date__lte=active_year.end_date)
    
    # If student has no attendance within active_year session start, fallback to student's all-time attendance
    if session_start and yearly_att.count() == 0 and Attendance.objects.filter(student=student).exists():
        yearly_att = Attendance.objects.filter(student=student)
        
    y_dates = list(yearly_att.values_list('date', flat=True))
    y_holidays = get_holiday_dates(min(y_dates), max(y_dates), grade=grade_obj) if y_dates else set()
    
    yearly_att_stats = yearly_att.exclude(date__in=y_holidays, status='absent')
    yearly_total = yearly_att_stats.count()
    yearly_present = yearly_att_stats.filter(status='present').count()
    yearly_attended = yearly_att_stats.filter(status__in=['present', 'late', 'excused']).count()
    attendance_yearly_percentage = round((yearly_attended / yearly_total * 100), 2) if yearly_total > 0 else 0
        
    # Get exam progress reports & real exam marks
    is_student_user = hasattr(request.user, 'profile') and request.user.profile.role == 'student'
    
    # Dynamic progress reports from MarkEntry records
    student_exam_types = ExamType.objects.filter(markentry__student=student).distinct().order_by('order', 'name')
    if is_student_user:
        student_exam_types = student_exam_types.filter(is_published=True)
        
    dynamic_exam_reports = []
    for et in student_exam_types:
        report_data = get_dynamic_student_progress(student, et)
        if report_data and report_data.get('has_marks'):
            dynamic_exam_reports.append(report_data)

    # Saved ProgressReport model objects (as fallback or addition)
    progress_reports = ProgressReport.objects.filter(student=student).select_related('exam_type').order_by('-generated_at')
    if is_student_user:
        progress_reports = progress_reports.filter(exam_type__is_published=True)
        
    context = {
        'student': student,
        'enrollment': enrollment,
        'active_year': active_year,
        'today_attendance': today_attendance,
        'today_status': today_status,
        'today_holiday': today_holiday,
        'session_start': session_start,
        'monthly_total': monthly_total,
        'monthly_present': monthly_present,
        'attendance_monthly_percentage': attendance_monthly_percentage,
        'current_month_name': current_month_name,
        'selected_month': current_month,
        'selected_year': curr_year,
        'months_choices': months_choices,
        'years_choices': years_choices,
        'calendar_weeks': calendar_weeks,
        'recent_attendances': recent_attendances,
        'yearly_total': yearly_total,
        'yearly_present': yearly_present,
        'attendance_yearly_percentage': attendance_yearly_percentage,
        'progress_reports': progress_reports,
        'dynamic_exam_reports': dynamic_exam_reports,
    }
    return render(request, 'students/student_profile.html', context)

@student_own_data_required
def student_edit(request, pk):
    """Edit an existing student"""
    student = get_object_or_404(Student, id=pk)
    
    # Get all academic years for the dropdown
    academic_years = AcademicYear.objects.all().order_by('-start_date')
    active_year = AcademicYear.objects.filter(is_active=True).first()
    
    # Get current enrollment (prefer the active year, or the most recent one if no active year)
    # But wait, if they are editing a specific enrollment for a specific year, 
    # we should ideally pass that year. For now, we look at active year or latest.
    enrollment = None
    selected_year = active_year
    
    if request.GET.get('year'):
        selected_year = AcademicYear.objects.filter(id=request.GET.get('year')).first()
        
    if selected_year:
        enrollment = Enrollment.objects.filter(student=student, academic_year=selected_year).first()
    elif student.enrollments.exists():
        enrollment = student.enrollments.first()
        selected_year = enrollment.academic_year

    if request.method == 'POST':
        student_id = request.POST.get('student_id')
        first_name = request.POST.get('first_name')
        last_name = request.POST.get('last_name')
        grade_id = request.POST.get('grade')
        division_id = request.POST.get('division') or None
        room_id = request.POST.get('room') or None
        
        section_id = request.POST.get('section') or None
        if grade_id:
            grade_obj = Grade.objects.filter(id=grade_id).first()
            if grade_obj and grade_obj.section:
                section_id = grade_obj.section.id

        student_type = request.POST.get('student_type', 'day_scholar')
        email = request.POST.get('email', '')
        phone = request.POST.get('phone', '')
        address = request.POST.get('address', '')
        bus_stop_id = request.POST.get('bus_stop') if student_type == 'day_scholar' else None
        
        # Get the selected academic year from the form
        form_year_id = request.POST.get('academic_year_id')
        form_year = None
        if form_year_id:
            form_year = AcademicYear.objects.filter(id=form_year_id).first()
        else:
            form_year = active_year

        is_student = hasattr(request.user, 'profile') and request.user.profile.role == 'student'

        if is_student:
            student.email = email
            student.phone = phone
            student.address = address
            student.save()

            if request.user.email != email:
                request.user.email = email
                request.user.save()

            # Optional password update in student edit
            current_password = request.POST.get('current_password', '').strip()
            new_password = request.POST.get('new_password', '').strip()
            confirm_password = request.POST.get('confirm_password', '').strip()

            if current_password or new_password or confirm_password:
                if not current_password:
                    messages.error(request, "Current password is required to change password.")
                    return redirect('students:student_profile', pk=student.id)
                if not request.user.check_password(current_password):
                    messages.error(request, "Current password is incorrect.")
                    return redirect('students:student_profile', pk=student.id)
                if new_password and new_password == confirm_password:
                    request.user.set_password(new_password)
                    request.user.save()
                    profile = request.user.profile
                    profile.initial_password = new_password
                    profile.save()
                    from django.contrib.auth import update_session_auth_hash
                    update_session_auth_hash(request, request.user)
                    messages.success(request, 'Your profile and password have been updated successfully!')
                else:
                    messages.error(request, 'Password confirmation mismatch.')
                    return redirect('students:student_profile', pk=student.id)
            else:
                messages.success(request, 'Your profile details were updated successfully!')
            
            return redirect('students:student_profile', pk=student.id)
        else:
            # Check duplicate student ID, but allow same ID for this student
            if Student.objects.exclude(id=student.id).filter(student_id=student_id).exists():
                messages.error(request, f'Student ID {student_id} already exists.')
            else:
                student.student_id = student_id
                student.first_name = first_name
                student.last_name = last_name
                student.student_type = student_type
                student.email = email
                student.phone = phone
                student.address = address
                student.bus_stop_id = bus_stop_id
                student.save()
                
                siblings_ids = request.POST.getlist('siblings')
                student.siblings.set(siblings_ids)
                
                if form_year:
                    # Find if an enrollment already exists for this specific student and year
                    year_enrollment = Enrollment.objects.filter(student=student, academic_year=form_year).first()
                    if year_enrollment:
                        year_enrollment.grade_id = grade_id
                        year_enrollment.section_id = section_id
                        year_enrollment.division_id = division_id
                        year_enrollment.room_id = room_id
                        year_enrollment.save()
                    else:
                        Enrollment.objects.create(
                            student=student,
                            academic_year=form_year,
                            grade_id=grade_id,
                            section_id=section_id,
                            division_id=division_id,
                            room_id=room_id
                        )

                messages.success(request, f'Student {student.full_name} updated successfully for {form_year.name if form_year else "the selected year"}!')
                return redirect('students:student_list')

    divisions = Division.objects.all()
    rooms = Room.objects.all()
    sections = Section.objects.all().order_by('order', 'name')
    grades = Grade.objects.all().order_by('order', 'name')
    all_students = Student.objects.filter(is_active=True).exclude(id=student.id).order_by('first_name', 'last_name')
    from fees.models import BusStop
    bus_stops = BusStop.objects.all().order_by('stop_name')

    context = {
        'student': student,
        'divisions': divisions,
        'rooms': rooms,
        'sections': sections,
        'grades': grades,
        'all_students': all_students,
        'academic_years': academic_years,
        'selected_year': selected_year,
        'active_year': active_year,
        'enrollment': enrollment,
        'bus_stops': bus_stops,
    }
    return render(request, 'students/student_edit.html', context)

@role_required(['admin', 'ntstaff'])
def create_student_user(request, pk):
    """Create a linked User account for an existing student"""
    if request.method == 'POST':
        student = get_object_or_404(Student, id=pk)
        
        # Check if already linked
        if hasattr(student, 'user_profile') and student.user_profile:
            messages.error(request, f'Student {student.full_name} already has a linked user account.')
            return redirect('students:student_edit', pk=pk)
            
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        
        if not username or not password:
            messages.error(request, 'Username and password are required.')
            return redirect('students:student_edit', pk=pk)
            
        # Check if username exists
        if User.objects.filter(username=username).exists():
            messages.error(request, f'Username "{username}" is already taken.')
            return redirect('students:student_edit', pk=pk)
            
        try:
            # Create the auth User
            user = User.objects.create_user(
                username=username,
                password=password,
                first_name=student.first_name,
                last_name=student.last_name,
                email=student.email or ''
            )
            
            # The signal automatically created a UserProfile for this user with role='ntstaff'.
            # We need to fetch it and update it to 'student' and link the student record.
            profile = user.profile
            profile.role = 'student'
            profile.student_record = student
            profile.save()
            
            messages.success(request, f'Login account created successfully for {student.full_name}!')
            
        except Exception as e:
            messages.error(request, f'Error creating user account: {str(e)}')
            
    return redirect('students:student_edit', pk=pk)


@role_required(['admin'])
def student_delete(request, pk):
    student = get_object_or_404(Student, pk=pk)
    student.delete()
    messages.success(request, "Student deleted successfully.")
    return redirect('students:student_list')

from django.shortcuts import render
from django.db.models import Count, Q, Avg
from django.utils import timezone
from datetime import datetime, timedelta, date
from collections import defaultdict
from calendar import monthrange


@role_required(['admin', 'teacher'])
def attendance_analytics(request):
    """Enhanced attendance analytics with multiple time ranges"""

    # Get filter parameters
    report_type = request.GET.get('report_type', 'daily')  # daily, monthly, quarterly, yearly, custom
    selected_date = request.GET.get('date', date.today().isoformat())
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    section_id = request.GET.get('section')
    grade = request.GET.get('grade')
    division_id = request.GET.get('division')

    # Parse selected date
    try:
        current_date = datetime.strptime(selected_date, '%Y-%m-%d').date()
    except:
        current_date = date.today()

    # Calculate date ranges based on report type
    if report_type == 'daily':
        start_date = current_date
        end_date = current_date
    elif report_type == 'monthly':
        start_date = current_date.replace(day=1)
        _, last_day = monthrange(current_date.year, current_date.month)
        end_date = current_date.replace(day=last_day)
    elif report_type == 'quarterly':
        # Get current quarter
        quarter = (current_date.month - 1) // 3 + 1
        start_month = (quarter - 1) * 3 + 1
        start_date = date(current_date.year, start_month, 1)
        end_month = start_month + 2
        _, last_day = monthrange(current_date.year, end_month)
        end_date = date(current_date.year, end_month, last_day)
    elif report_type == 'yearly':
        start_date = date(current_date.year, 1, 1)
        end_date = date(current_date.year, 12, 31)
    elif report_type == 'custom' and date_from and date_to:
        start_date = datetime.strptime(date_from, '%Y-%m-%d').date()
        end_date = datetime.strptime(date_to, '%Y-%m-%d').date()
    else:
        start_date = current_date
        end_date = current_date

    # Base queryset
    attendances = Attendance.objects.filter(
        date__gte=start_date,
        date__lte=end_date,
        enrollment__academic_year__is_active=True
    ).select_related('student', 'enrollment', 'enrollment__division', 'enrollment__room')

    # Apply filters
    if section_id:
        attendances = attendances.filter(enrollment__section_id=section_id)
    if grade:
        attendances = attendances.filter(enrollment__grade=grade)
    if division_id:
        attendances = attendances.filter(enrollment__division_id=division_id)

    # Exclude holiday absences from statistics calculations
    h_dates = get_holiday_dates(start_date, end_date)
    stats_attendances = attendances.exclude(date__in=h_dates, status='absent')

    # Calculate overall statistics
    total_records = stats_attendances.count()
    present_count = stats_attendances.filter(status='present').count()
    absent_count = stats_attendances.filter(status='absent').count()
    late_count = stats_attendances.filter(status='late').count()
    excused_count = stats_attendances.filter(status='excused').count()

    overall_percentage = round((present_count / total_records * 100), 2) if total_records > 0 else 0
    present_percentage = round((present_count / total_records * 100), 2) if total_records > 0 else 0
    absent_percentage = round((absent_count / total_records * 100), 2) if total_records > 0 else 0
    late_percentage = round((late_count / total_records * 100), 2) if total_records > 0 else 0
    excused_percentage = round((excused_count / total_records * 100), 2) if total_records > 0 else 0

    # Division-wise breakdown
    division_stats = {}

    # Get distinct combinations of section, grade and division
    grade_div_combinations = stats_attendances.values_list(
        'enrollment__section__id',
        'enrollment__section__name',
        'enrollment__grade__id',
        'enrollment__grade__name',
        'enrollment__division__id',
        'enrollment__division__name'
    ).distinct()

    for sec_id, sec_name, grade_id_val, grade_name_val, div_id, div_name in grade_div_combinations:
        # Filter attendances for this specific grade + division combination
        div_attendances = stats_attendances.filter(
            enrollment__section_id=sec_id,
            enrollment__grade_id=grade_id_val,
            enrollment__division_id=div_id
        )

        div_total = div_attendances.count()
        div_present = div_attendances.filter(status='present').count()
        div_absent = div_attendances.filter(status='absent').count()
        div_late = div_attendances.filter(status='late').count()
        div_excused = div_attendances.filter(status='excused').count()

        div_percentage = round((div_present / div_total * 100), 2) if div_total > 0 else 0

        # Create a unique key for section + grade + division
        sec_name_display = sec_name or 'No Section'
        key = f"{sec_name_display} - {grade_name_val or 'N/A'} - {div_name or 'No Division'}"

        division_stats[key] = {
            'id': div_id,
            'section': sec_name_display,
            'grade_id': grade_id_val,
            'grade': grade_name_val,
            'division': div_name,
            'total': div_total,
            'present': div_present,
            'absent': div_absent,
            'late': div_late,
            'excused': div_excused,
            'percentage': div_percentage,
            'status': 'good' if div_percentage >= 85 else 'warning' if div_percentage >= 75 else 'critical'
        }

    # Sort division_stats by section, grade and division name
    division_stats = dict(sorted(division_stats.items(), key=lambda x: (x[1]['section'] or '', x[1]['grade'] or '', x[1]['division'] or '')))

    # Student-wise statistics (for detailed reports)
    student_stats = []
    if report_type in ['monthly', 'quarterly', 'yearly', 'custom']:
        enrollments = Enrollment.objects.filter(academic_year__is_active=True, student__is_active=True).select_related('student', 'division', 'grade')
        if grade:
            enrollments = enrollments.filter(grade_id=grade)
        if division_id:
            enrollments = enrollments.filter(division_id=division_id)

        for enrollment in enrollments[:100]:  # Limit to avoid performance issues
            student_attendances = stats_attendances.filter(student=enrollment.student)
            total = student_attendances.count()
            present = student_attendances.filter(status='present').count()
            absent = student_attendances.filter(status='absent').count()
            late = student_attendances.filter(status='late').count()

            if total > 0:
                percentage = round((present / total * 100), 2)
                student_stats.append({
                    'student': enrollment.student,
                    'enrollment': enrollment,
                    'total': total,
                    'present': present,
                    'absent': absent,
                    'late': late,
                    'percentage': percentage,
                    'status': 'good' if percentage >= 85 else 'warning' if percentage >= 75 else 'critical'
                })

        # Sort by percentage (lowest first for attention)
        student_stats.sort(key=lambda x: x['percentage'])

    # Daily trend (last 7 days for daily/monthly views)
    daily_trend = []
    if report_type in ['daily', 'monthly']:
        for i in range(6, -1, -1):
            trend_date = current_date - timedelta(days=i)
            day_attendances = Attendance.objects.filter(date=trend_date, enrollment__academic_year__is_active=True)
            if section_id:
                day_attendances = day_attendances.filter(enrollment__section_id=section_id)
            if grade:
                day_attendances = day_attendances.filter(enrollment__grade_id=grade)
            if division_id:
                day_attendances = day_attendances.filter(enrollment__division_id=division_id)

            h_dates_trend = get_holiday_dates(trend_date, trend_date)
            if trend_date in h_dates_trend:
                day_attendances = day_attendances.exclude(status='absent')

            day_total = day_attendances.count()
            day_present = day_attendances.filter(status='present').count()
            day_percentage = round((day_present / day_total * 100), 2) if day_total > 0 else 0

            daily_trend.append({
                'date': trend_date,
                'percentage': day_percentage,
                'total': day_total
            })

    # Get available grades and divisions for filters
    grades = Grade.objects.all().order_by('order', 'name')
    divisions = Division.objects.all()

    # Handle CSV export
    if request.GET.get('export') == 'csv':
        import csv
        from django.http import HttpResponse

        response = HttpResponse(content_type='text/csv')
        filename = f'attendance_report_{report_type}_{start_date}_to_{end_date}.csv'
        response['Content-Disposition'] = f'attachment; filename="{filename}"'

        writer = csv.writer(response)

        # Write header
        writer.writerow(['Attendance Report'])
        writer.writerow([f'Period: {start_date} to {end_date}'])
        writer.writerow([f'Report Type: {report_type}'])
        writer.writerow([])

        # Overall statistics
        writer.writerow(['Overall Statistics'])
        writer.writerow(['Metric', 'Count', 'Percentage'])
        writer.writerow(['Total Records', total_records, ''])
        writer.writerow(['Present', present_count, f'{overall_percentage}%'])
        writer.writerow(['Absent', absent_count, f'{round(absent_count/total_records*100, 2) if total_records > 0 else 0}%'])
        writer.writerow(['Late', late_count, f'{round(late_count/total_records*100, 2) if total_records > 0 else 0}%'])
        writer.writerow(['Excused', excused_count, f'{round(excused_count/total_records*100, 2) if total_records > 0 else 0}%'])
        writer.writerow([])

        # Division-wise statistics
        if division_stats:
            writer.writerow(['Division-wise Statistics'])
            writer.writerow(['Class Details', 'Total', 'Present', 'Absent', 'Late', 'Excused', 'Percentage', 'Status'])
            for key, stats in division_stats.items():
                writer.writerow([
                    key,
                    stats['total'],
                    stats['present'],
                    stats['absent'],
                    stats['late'],
                    stats['excused'],
                    f"{stats['percentage']}%",
                    stats['status']
                ])
            writer.writerow([])

        # Student-wise statistics
        if student_stats:
            writer.writerow(['Student-wise Statistics'])
            writer.writerow(['Student ID', 'Name', 'Section', 'Grade', 'Division', 'Total', 'Present', 'Absent', 'Late', 'Percentage', 'Status'])
            for stat in student_stats:
                writer.writerow([
                    stat['student'].student_id,
                    stat['student'].full_name,
                    stat['enrollment'].section.name if stat['enrollment'].section else '-',
                    stat['enrollment'].grade,
                    stat['enrollment'].division.name if stat['enrollment'].division else '-',
                    stat['total'],
                    stat['present'],
                    stat['absent'],
                    stat['late'],
                    f"{stat['percentage']}%",
                    stat['status']
                ])

        return response

    context = {
        'report_type': report_type,
        'selected_date': selected_date,
        'date_from': date_from,
        'date_to': date_to,
        'selected_grade': grade,
        'selected_division': division_id,
        'selected_section': section_id,
        'grades': grades,
        'divisions': divisions,
        'sections': Section.objects.all().order_by('order', 'name'),
        'total_records': total_records,
        'present_count': present_count,
        'absent_count': absent_count,
        'late_count': late_count,
        'excused_count': excused_count,
        'overall_percentage': overall_percentage,
        'present_percentage': present_percentage,
        'absent_percentage': absent_percentage,
        'late_percentage': late_percentage,
        'excused_percentage': excused_percentage,
        'division_stats': division_stats,
        'student_stats': student_stats,
        'daily_trend': daily_trend,
        'start_date': start_date,
        'end_date': end_date,
    }

    return render(request, 'students/attendance_analytics.html', context)


@role_required(['admin', 'teacher', 'accountant', 'ntstaff'])
def low_attendance_students(request):
    """
    Dedicated view to track and manage students with low attendance / attendance shortage.
    Rules:
    - Normal Mandatory Attendance Requirement: 85%
    - Medical Exemption / Condonation Minimum: 70%
    - Critical Shortage: < 70%
    - Condonable Shortage: 70% to 84.99%
    - Regular / Eligible: >= 85%
    """
    import math
    import csv
    active_year = AcademicYear.objects.filter(is_active=True).first()
    academic_years = AcademicYear.objects.all().order_by('-start_date')
    
    selected_year_id = request.GET.get('academic_year')
    selected_year = AcademicYear.objects.filter(id=selected_year_id).first() if selected_year_id else active_year
    
    grade_id = request.GET.get('grade')
    division_id = request.GET.get('division')
    section_id = request.GET.get('section')
    status_filter = request.GET.get('status_filter', 'all_low')  # all_low (<85%), critical (<70%), condonable (70-85%), medical_claimed, all
    search_query = request.GET.get('search', '').strip()
    date_from_str = request.GET.get('date_from', '')
    date_to_str = request.GET.get('date_to', '')
    
    today = date.today()
    
    # Base Enrollments query for the selected year
    enrollments_qs = Enrollment.objects.filter(student__is_active=True).select_related(
        'student', 'grade', 'division', 'section', 'academic_year'
    )
    if selected_year:
        enrollments_qs = enrollments_qs.filter(academic_year=selected_year)
    if grade_id:
        enrollments_qs = enrollments_qs.filter(grade_id=grade_id)
    if division_id:
        enrollments_qs = enrollments_qs.filter(division_id=division_id)
    if section_id:
        enrollments_qs = enrollments_qs.filter(grade__section_id=section_id)
    if search_query:
        enrollments_qs = enrollments_qs.filter(
            Q(student__first_name__icontains=search_query) |
            Q(student__last_name__icontains=search_query) |
            Q(student__student_id__icontains=search_query)
        )
        
    enrollments = list(enrollments_qs)
    student_ids = [e.student_id for e in enrollments]
    
    custom_start = None
    custom_end = None
    if date_from_str:
        try:
            custom_start = datetime.strptime(date_from_str, '%Y-%m-%d').date()
        except ValueError:
            custom_start = None
    if date_to_str:
        try:
            custom_end = datetime.strptime(date_to_str, '%Y-%m-%d').date()
        except ValueError:
            custom_end = None
            
    holiday_cache = {}
    
    att_qs = Attendance.objects.filter(student_id__in=student_ids)
    if selected_year:
        att_qs = att_qs.filter(enrollment__academic_year=selected_year)
    if custom_start:
        att_qs = att_qs.filter(date__gte=custom_start)
    if custom_end:
        att_qs = att_qs.filter(date__lte=custom_end)
        
    attendances_by_student = {}
    for att in att_qs.only('student_id', 'date', 'status', 'remarks'):
        attendances_by_student.setdefault(att.student_id, []).append(att)
        
    student_list = []
    
    total_analyzed = 0
    total_low_attendance = 0  # < 85%
    total_critical = 0        # < 70%
    total_condonable = 0     # 70% - 84.99%
    total_regular = 0        # >= 85%
    total_medical_cases = 0
    total_pct_sum = 0
    
    medical_keywords = {'medical', 'sick', 'hospital', 'doctor', 'health', 'ill', 'fever', 'treatment', 'surgery', 'injury', 'accident', 'clinic', 'pharma', 'leave'}
    
    for enrollment in enrollments:
        student = enrollment.student
        grade_obj = enrollment.grade
        
        if custom_start:
            s_start = custom_start
        elif grade_obj and grade_obj.session_start_date:
            s_start = grade_obj.session_start_date
        elif selected_year and selected_year.start_date:
            s_start = selected_year.start_date
        else:
            s_start = None
            
        if custom_end:
            s_end = custom_end
        elif selected_year and selected_year.end_date and selected_year.end_date < today:
            s_end = selected_year.end_date
        else:
            s_end = today
            
        grade_id_key = grade_obj.id if grade_obj else 0
        if (grade_id_key, s_start, s_end) not in holiday_cache:
            holiday_cache[(grade_id_key, s_start, s_end)] = get_holiday_dates(s_start, s_end, grade=grade_obj) if (s_start and s_end) else set()
        holidays = holiday_cache[(grade_id_key, s_start, s_end)]
        
        st_records = attendances_by_student.get(student.id, [])
        valid_records = []
        for r in st_records:
            if s_start and r.date < s_start:
                continue
            if s_end and r.date > s_end:
                continue
            if r.date in holidays and r.status == 'absent':
                continue
            valid_records.append(r)
            
        total_working = len(valid_records)
        present_count = 0
        late_count = 0
        excused_count = 0
        absent_count = 0
        medical_count = 0
        medical_reasons = []
        
        for r in valid_records:
            if r.status == 'present':
                present_count += 1
            elif r.status == 'late':
                late_count += 1
            elif r.status == 'excused':
                excused_count += 1
                medical_count += 1
                if r.remarks:
                    medical_reasons.append(f"{r.date.strftime('%d/%m')}: {r.remarks}")
            elif r.status == 'absent':
                absent_count += 1
                if r.remarks:
                    rem_lower = r.remarks.lower()
                    if any(kw in rem_lower for kw in medical_keywords):
                        medical_count += 1
                        medical_reasons.append(f"{r.date.strftime('%d/%m')}: {r.remarks}")
                        
        attended_count = present_count + late_count
        attendance_pct = round((attended_count / total_working * 100), 2) if total_working > 0 else 0.0
        medical_adjusted_pct = round(((attended_count + medical_count) / total_working * 100), 2) if total_working > 0 else 0.0
        
        if attendance_pct < 85.0 and total_working > 0:
            target_85_needed = math.ceil((0.85 * total_working - attended_count) / 0.15)
            target_85_needed = max(1, target_85_needed)
        else:
            target_85_needed = 0
            
        if attendance_pct < 70.0 and total_working > 0:
            target_70_needed = math.ceil((0.70 * total_working - attended_count) / 0.30)
            target_70_needed = max(1, target_70_needed)
        else:
            target_70_needed = 0

        # Normal mandatory: 85%, Medical threshold: 70%
        if attendance_pct >= 85.0:
            category = 'regular'
            category_label = 'Eligible (≥85%)'
            badge_class = 'success'
            condonation_status = 'Meets Regular Mandatory Threshold'
        elif attendance_pct >= 70.0:
            category = 'condonable'
            category_label = 'Shortage (70% - 85%)'
            badge_class = 'warning'
            if medical_count > 0:
                condonation_status = 'Eligible for Medical Condonation (≥70%)'
            else:
                condonation_status = 'Requires Medical Proof for Exemption (≥70%)'
        else:
            category = 'critical'
            category_label = 'Critical Shortage (<70%)'
            badge_class = 'danger'
            condonation_status = 'Ineligible / Below Medical Floor (<70%)'

        has_medical = (medical_count > 0)
        
        total_analyzed += 1
        total_pct_sum += attendance_pct
        if attendance_pct < 85.0:
            total_low_attendance += 1
        if attendance_pct < 70.0:
            total_critical += 1
        elif 70.0 <= attendance_pct < 85.0:
            total_condonable += 1
        else:
            total_regular += 1
            
        if has_medical:
            total_medical_cases += 1
            
        # Status filtering
        if status_filter == 'all_low' and attendance_pct >= 85.0:
            continue
        elif status_filter == 'critical' and category != 'critical':
            continue
        elif status_filter == 'condonable' and category != 'condonable':
            continue
        elif status_filter == 'medical_claimed' and not has_medical:
            continue
            
        student_list.append({
            'student': student,
            'enrollment': enrollment,
            'total_working': total_working,
            'attended_count': attended_count,
            'present_count': present_count,
            'late_count': late_count,
            'excused_count': excused_count,
            'absent_count': absent_count,
            'medical_count': medical_count,
            'medical_reasons': medical_reasons,
            'has_medical': has_medical,
            'attendance_pct': attendance_pct,
            'medical_adjusted_pct': medical_adjusted_pct,
            'category': category,
            'category_label': category_label,
            'badge_class': badge_class,
            'condonation_status': condonation_status,
            'target_85_needed': target_85_needed,
            'target_70_needed': target_70_needed,
        })
        
    # Sort students by Grade (order, name), then Division name, then attendance % ascending, then name
    def student_sort_key(item):
        e = item['enrollment']
        grade = e.grade if e else None
        division = e.division if e else None
        grade_order = grade.order if grade else 9999
        grade_name = grade.name if grade else 'ZZZ'
        div_name = division.name if division else ''
        pct = item['attendance_pct']
        st_name = item['student'].first_name
        return (grade_order, grade_name, div_name, pct, st_name)

    student_list.sort(key=student_sort_key)
    avg_institution_pct = round((total_pct_sum / total_analyzed), 1) if total_analyzed > 0 else 0.0

    # Distribute students under each Grade + Division heading
    from collections import OrderedDict
    grouped_students = OrderedDict()
    for item in student_list:
        e = item['enrollment']
        grade = e.grade if e else None
        division = e.division if e else None

        if grade and division:
            group_key = f"{grade.name} - {division.name}"
        elif grade:
            group_key = f"{grade.name}"
        else:
            group_key = "Unassigned Class"

        if group_key not in grouped_students:
            grouped_students[group_key] = {
                'display_name': group_key,
                'grade': grade,
                'division': division,
                'students': []
            }
        grouped_students[group_key]['students'].append(item)

    # Export to Excel (.xlsx) - Columns: Sl No, Name, Total Working Days, Attended, Absent, Percentage
    if request.GET.get('export') in ['xlsx', 'excel', 'csv']:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Shortage Students"
        ws.views.sheetView[0].showGridLines = True

        # Styles
        font_title = Font(name="Calibri", size=13, bold=True, color="FFFFFF")
        fill_title = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")

        font_sub = Font(name="Calibri", size=9, italic=True, color="475569")
        fill_sub = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")

        font_group = Font(name="Calibri", size=11, bold=True, color="0F172A")
        fill_group = PatternFill(start_color="E0E7FF", end_color="E0E7FF", fill_type="solid")

        font_header = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        fill_header = PatternFill(start_color="334155", end_color="334155", fill_type="solid")

        font_data = Font(name="Calibri", size=10)
        font_data_bold = Font(name="Calibri", size=10, bold=True)

        thin_border = Border(
            left=Side(style='thin', color='CBD5E1'),
            right=Side(style='thin', color='CBD5E1'),
            top=Side(style='thin', color='CBD5E1'),
            bottom=Side(style='thin', color='CBD5E1')
        )

        # Row 1: Title Banner
        ws.merge_cells('A1:F1')
        ws['A1'] = "ATTENDANCE SHORTAGE & CONDONATION REPORT"
        ws['A1'].font = font_title
        ws['A1'].fill = fill_title
        ws['A1'].alignment = Alignment(horizontal='center', vertical='center')
        ws.row_dimensions[1].height = 28

        # Row 2: Metadata
        ws.merge_cells('A2:F2')
        year_name = selected_year.name if selected_year else "Active Year"
        ws['A2'] = f"Academic Year: {year_name}  |  Generated: {today.strftime('%d-%m-%Y')}  |  Standard Requirement: ≥85%  |  Medical Floor: 70%"
        ws['A2'].font = font_sub
        ws['A2'].fill = fill_sub
        ws['A2'].alignment = Alignment(horizontal='center', vertical='center')
        ws.row_dimensions[2].height = 20

        current_row = 4
        headers = ["Sl No", "Name", "Total Working Days", "Attended", "Absent", "Percentage"]

        if not grouped_students:
            ws.merge_cells(f'A{current_row}:F{current_row}')
            ws[f'A{current_row}'] = "No shortage student records found for the selected filter."
            ws[f'A{current_row}'].font = font_data
            ws[f'A{current_row}'].alignment = Alignment(horizontal='center', vertical='center')
        else:
            for group_key, group in grouped_students.items():
                # Grade + Division heading
                ws.merge_cells(f'A{current_row}:F{current_row}')
                heading_text = f"Class / Division: {group['display_name']}  ({len(group['students'])} Shortage Student{'s' if len(group['students']) != 1 else ''})"
                ws[f'A{current_row}'] = heading_text
                ws[f'A{current_row}'].font = font_group
                ws[f'A{current_row}'].fill = fill_group
                ws[f'A{current_row}'].alignment = Alignment(horizontal='left', vertical='center', indent=1)
                ws.row_dimensions[current_row].height = 24
                current_row += 1

                # Column headers
                ws.row_dimensions[current_row].height = 22
                for col_idx, h in enumerate(headers, start=1):
                    cell = ws.cell(row=current_row, column=col_idx, value=h)
                    cell.font = font_header
                    cell.fill = fill_header
                    cell.alignment = Alignment(horizontal='left' if h == 'Name' else 'center', vertical='center')
                    cell.border = thin_border
                current_row += 1

                # Student rows under this heading
                for sl_no, row_data in enumerate(group['students'], start=1):
                    s = row_data['student']
                    pct_val = row_data['attendance_pct']

                    row_values = [
                        sl_no,
                        f"{s.full_name} ({s.student_id})",
                        row_data['total_working'],
                        row_data['attended_count'],
                        row_data['absent_count'],
                        f"{pct_val}%"
                    ]

                    ws.row_dimensions[current_row].height = 20
                    for col_idx, val in enumerate(row_values, start=1):
                        cell = ws.cell(row=current_row, column=col_idx, value=val)
                        cell.border = thin_border

                        if col_idx == 1:
                            cell.alignment = Alignment(horizontal='center', vertical='center')
                            cell.font = font_data
                        elif col_idx == 2:
                            cell.alignment = Alignment(horizontal='left', vertical='center')
                            cell.font = font_data_bold
                        elif col_idx in [3, 4, 5]:
                            cell.alignment = Alignment(horizontal='center', vertical='center')
                            if col_idx == 4:
                                cell.font = Font(name="Calibri", size=10, bold=True, color="15803D")
                            elif col_idx == 5:
                                cell.font = Font(name="Calibri", size=10, bold=True, color="B91C1C")
                            else:
                                cell.font = font_data
                        elif col_idx == 6:
                            cell.alignment = Alignment(horizontal='center', vertical='center')
                            if pct_val < 70.0:
                                cell.font = Font(name="Calibri", size=10, bold=True, color="DC2626")
                            elif pct_val < 85.0:
                                cell.font = Font(name="Calibri", size=10, bold=True, color="D97706")
                            else:
                                cell.font = Font(name="Calibri", size=10, bold=True, color="16A34A")

                    current_row += 1

                # Spacer row after each group
                current_row += 1

        # Column widths
        col_widths = {
            'A': 10,  # Sl No
            'B': 34,  # Name
            'C': 22,  # Total Working Days
            'D': 14,  # Attended
            'E': 14,  # Absent
            'F': 16,  # Percentage
        }
        for col_letter, width in col_widths.items():
            ws.column_dimensions[col_letter].width = width

        response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        clean_yr = (selected_year.name if selected_year else 'active').replace('/', '-').replace(' ', '_')
        filename = f"attendance_shortage_{clean_yr}_{today.strftime('%Y%m%d')}.xlsx"
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        wb.save(response)
        return response

    sections = Section.objects.all().order_by('order', 'name')
    grades = Grade.objects.all().order_by('order', 'name')
    divisions = Division.objects.all()

    context = {
        'student_list': student_list,
        'grouped_students': grouped_students,
        'total_analyzed': total_analyzed,
        'total_low_attendance': total_low_attendance,
        'total_critical': total_critical,
        'total_condonable': total_condonable,
        'total_regular': total_regular,
        'total_medical_cases': total_medical_cases,
        'avg_institution_pct': avg_institution_pct,
        'academic_years': academic_years,
        'selected_year': selected_year,
        'sections': sections,
        'grades': grades,
        'divisions': divisions,
        'selected_section': section_id,
        'selected_grade': grade_id,
        'selected_division': division_id,
        'status_filter': status_filter,
        'search_query': search_query,
        'date_from': date_from_str,
        'date_to': date_to_str,
    }
    return render(request, 'students/low_attendance_students.html', context)

# Detect students absent 3+ days in a row
def get_consecutive_absences(student_id, days=3):
    recent = Attendance.objects.filter(
        student_id=student_id,
        date__gte=date.today() - timedelta(days=days)
    ).order_by('-date')

    return all(a.status == 'absent' for a in recent[:days])

from collections import defaultdict
from django.shortcuts import render
from .models import MarkEntry, ExamType

@role_required(['admin', 'teacher'])
def performance_analysis(request):
    exam_type_id = request.GET.get('exam_type')

    exam_types = ExamType.objects.all()
    toppers_by_class = []

    selected_exam_obj = None
    if exam_type_id:
        selected_exam_obj = ExamType.objects.filter(id=exam_type_id).first()


    if exam_type_id:
        entries = MarkEntry.objects.select_related(
            'student',
            'enrollment',
            'enrollment__section',
            'enrollment__division',
            'exam_type',
            'subject',
        ).filter(exam_type_id=exam_type_id)

        grouped = defaultdict(list)

        # Group by section + class + division
        for e in entries:
            key = (
                e.enrollment.section.name if e.enrollment and e.enrollment.section else "-",
                e.enrollment.grade if e.enrollment else "-",
                e.enrollment.division.name if e.enrollment and e.enrollment.division else "-"
            )
            grouped[key].append(e)

        overrides_max = {
            (esm.exam_type_id, esm.subject_id): esm.max_marks
            for esm in ExamSubjectMaxMark.objects.all()
        }
        overrides_pass = {
            (esm.exam_type_id, esm.subject_id): esm.pass_marks
            for esm in ExamSubjectMaxMark.objects.filter(pass_marks__isnull=False)
        }

        for (section, grade, division), marks in grouped.items():
            students = {}
            subjects_per_student = defaultdict(set)

            # -------------------------
            # Build student-wise data
            # -------------------------
            for m in marks:
                sid = m.student.id

                if sid not in students:
                    students[sid] = {
                        'name': m.student.full_name,
                        'total': 0,
                        'fail_count': 0,
                    }

                # Attach dynamic overrides
                ov_m = overrides_max.get((m.exam_type_id, m.subject_id))
                if ov_m is not None and ov_m > 0:
                    m.max_marks = ov_m
                elif m.subject and m.subject.max_marks:
                    m.max_marks = m.subject.max_marks

                ov_p = overrides_pass.get((m.exam_type_id, m.subject_id))
                if ov_p is not None and ov_p >= 0:
                    m.pass_marks = ov_p
                elif m.subject and m.subject.pass_marks is not None:
                    m.pass_marks = m.subject.pass_marks

                students[sid]['total'] += float(m.marks_obtained)
                subjects_per_student[sid].add(m.subject_id)

                # FAIL if below pass mark or grade is F/AB
                is_fail = not m.is_passed or str(m.grade_letter).strip().upper() in ['F', 'AB']
                if is_fail:
                    students[sid]['fail_count'] += 1

            # -------------------------
            # ABSENT = FAIL
            # -------------------------
            # find total subjects in this class
            all_subjects = set(m.subject_id for m in marks)

            for sid, st in students.items():
                attended_subjects = subjects_per_student.get(sid, set())
                absent_count = len(all_subjects - attended_subjects)

                st['fail_count'] += absent_count  # absent = fail

            # -------------------------
            # FILTER: ONLY FULL PASS STUDENTS
            # -------------------------
            passed_students = [
                st for st in students.values()
                if st['fail_count'] == 0
            ]

            if not passed_students:
                continue  # no toppers for this class

            # -------------------------
            # SORT & RANK
            # -------------------------
            ranked = sorted(
                passed_students,
                key=lambda x: -x['total']
            )

            for idx, st in enumerate(ranked):
                st['rank'] = idx + 1

            toppers_by_class.append({
                'section': section,
                'grade': grade,
                'division': division,
                'toppers': ranked[:3]  # 🥇🥈🥉 ONLY PASSED
            })

    context = {
        'exam_types': exam_types,
        'selected_exam': exam_type_id,
        'selected_exam_obj': selected_exam_obj,
        'toppers_by_class': toppers_by_class
    }
    return render(request, 'students/performance_analysis.html', context)

from django.http import HttpResponse
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import cm
from reportlab.platypus import Table, TableStyle, SimpleDocTemplate, Paragraph, Spacer, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from django.db.models import Max
from django.db.models import IntegerField
from django.db.models.functions import Cast



@role_required(['admin', 'teacher'])
def bulk_progress_report_print(request):
    """Render full multi-page printable progress reports for filtered or selected students"""
    student_ids_param = request.GET.get('student_ids')
    student_id = request.GET.get('student_id')
    exam_type_id = request.GET.get('exam_type')
    section_id = request.GET.get('section')
    grade_id = request.GET.get('grade')
    division_id = request.GET.get('division')
    academic_year_name = request.GET.get('academic_year', '')

    active_year = AcademicYear.objects.filter(is_active=True).first()
    if academic_year_name:
        year_obj = AcademicYear.objects.filter(name=academic_year_name).first()
        if year_obj:
            active_year = year_obj

    enrollments_query = Enrollment.objects.filter(academic_year=active_year, student__is_active=True).select_related('student', 'grade', 'division', 'section')

    if student_ids_param:
        ids_list = [int(s.strip()) for s in student_ids_param.split(',') if s.strip().isdigit()]
        if ids_list:
            enrollments_query = enrollments_query.filter(student_id__in=ids_list)
    elif student_id:
        enrollments_query = enrollments_query.filter(
            Q(student__student_id__icontains=student_id) |
            Q(student__first_name__icontains=student_id) |
            Q(student__last_name__icontains=student_id)
        )

    if section_id:
        enrollments_query = enrollments_query.filter(section_id=section_id)
    if grade_id:
        enrollments_query = enrollments_query.filter(grade_id=grade_id)
    if division_id:
        enrollments_query = enrollments_query.filter(division_id=division_id)

    enrollments = enrollments_query.order_by('grade__order', 'grade__name', 'division__name', 'student__first_name')

    if exam_type_id and exam_type_id != 'all':
        selected_exam_type = ExamType.objects.filter(id=exam_type_id).first()
    else:
        selected_exam_type = ExamType.objects.first()

    reports = []
    for enrollment in enrollments:
        rep_data = get_dynamic_student_progress(enrollment.student, selected_exam_type, active_year)
        reports.append(rep_data)

    context = {
        'reports': reports,
        'selected_exam_type': selected_exam_type,
        'active_year': active_year,
        'current_filters': {
            'student_id': student_id or '',
            'student_ids': student_ids_param or '',
            'exam_type': str(selected_exam_type.id) if selected_exam_type else (exam_type_id or 'all'),
            'section': section_id or '',
            'grade': grade_id or '',
            'division': division_id or '',
            'academic_year': active_year.name if active_year else '',
        }
    }
    return render(request, 'students/bulk_progress_report_print.html', context)


@role_required(['admin', 'teacher'])
def bulk_progress_report_pdf(request):
    """Generate multi-page PDF progress report booklet live for filtered students"""
    exam_type_id = request.GET.get('exam_type')
    section_id = request.GET.get('section')
    grade_id = request.GET.get('grade')
    division_id = request.GET.get('division')
    academic_year_name = request.GET.get('academic_year', '')

    active_year = AcademicYear.objects.filter(is_active=True).first()
    if academic_year_name:
        year_obj = AcademicYear.objects.filter(name=academic_year_name).first()
        if year_obj:
            active_year = year_obj

    enrollments = Enrollment.objects.filter(academic_year=active_year, student__is_active=True).select_related('student', 'grade', 'division', 'section')

    if section_id:
        enrollments = enrollments.filter(section_id=section_id)
    if grade_id:
        enrollments = enrollments.filter(grade_id=grade_id)
    if division_id:
        enrollments = enrollments.filter(division_id=division_id)

    if exam_type_id:
        exam_type = ExamType.objects.filter(id=exam_type_id).first()
    else:
        exam_type = ExamType.objects.first()

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="progress_reports.pdf"'

    c = canvas.Canvas(response, pagesize=A4)
    width, height = A4

    for enrollment in enrollments:
        student = enrollment.student
        report = get_dynamic_student_progress(student, exam_type, active_year)
        
        y = height - 2 * cm

        c.setFont("Helvetica-Bold", 14)
        c.drawCentredString(width / 2, y, "HAMDA INTERNATIONAL CAMPUS")
        y -= 0.7 * cm

        exam_title = exam_type.name.upper() if exam_type else "EXAMINATION"
        c.setFont("Helvetica-Bold", 12)
        c.drawCentredString(width / 2, y, f"{exam_title} - PROGRESS REPORT")
        y -= 0.8 * cm

        c.setLineWidth(1)
        c.line(2 * cm, y, width - 2 * cm, y)
        y -= 0.8 * cm

        c.setFont("Helvetica", 11)
        grade_str = enrollment.grade.name if enrollment.grade else '-'
        div_str = enrollment.division.name if enrollment.division else '-'
        year_str = enrollment.academic_year.name if enrollment.academic_year else '-'

        c.drawString(2 * cm, y, f"Student ID : {student.student_id}")
        c.drawString(width / 2 + 1 * cm, y, f"Exam : {exam_type.name if exam_type else '-'}")
        y -= 0.6 * cm
        c.drawString(2 * cm, y, f"Name       : {student.full_name}")
        c.drawString(width / 2 + 1 * cm, y, f"Academic Year : {year_str}")
        y -= 0.6 * cm
        c.drawString(2 * cm, y, f"Grade      : {grade_str}")
        c.drawString(width / 2 + 1 * cm, y, f"Division   : {div_str}")
        y -= 1 * cm

        c.setFont("Helvetica-Bold", 12)
        c.drawString(2 * cm, y, "Overall Performance")
        y -= 0.4 * cm

        overall_table = Table(
            [
                ["Total Marks", "Percentage", "Grade", "Status"],
                [
                    f"{report['total_marks_obtained']}/{report['total_max_marks']}" if report['has_marks'] else "-",
                    f"{report['overall_percentage']:.2f}%" if report['has_marks'] else "-",
                    report['overall_grade'],
                    "Marks Entered" if report['has_marks'] else "Pending"
                ]
            ],
            colWidths=[4 * cm] * 4
        )

        overall_table.setStyle(TableStyle([
            ('GRID', (0,0), (-1,-1), 1, colors.black),
            ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('FONT', (0,0), (-1,0), 'Helvetica-Bold'),
        ]))

        overall_table.wrapOn(c, width, height)
        overall_table.drawOn(c, 2 * cm, y - 1.5 * cm)
        y -= 2.5 * cm

        def draw_subject_table(title, entries, y_pos):
            if not entries:
                return y_pos

            c.setFont("Helvetica-Bold", 11)
            c.drawString(1.5 * cm, y_pos, title)
            y_pos -= 0.4 * cm

            data = [["Subject", "Obtained", "Max", "Pass", "Percentage", "Result", "Grade"]]

            for e in entries:
                m_str = "AB" if getattr(e, 'is_absent', False) or e.grade_letter == 'AB' else f"{e.marks_obtained:.0f}"
                max_str = f"{e.max_marks:.0f}" if hasattr(e, 'max_marks') else "-"
                pass_str = f"{e.pass_marks:.0f}" if hasattr(e, 'pass_marks') and e.pass_marks else "-"
                pct_str = "ABSENT" if getattr(e, 'is_absent', False) or e.grade_letter == 'AB' else f"{e.percentage:.1f}%"
                res_str = "PASS" if getattr(e, 'is_passed', False) else "FAIL"

                data.append([
                    e.subject.name,
                    m_str,
                    max_str,
                    pass_str,
                    pct_str,
                    res_str,
                    e.grade_letter
                ])

            table = Table(data, colWidths=[5.5*cm, 2.2*cm, 2.0*cm, 2.0*cm, 2.6*cm, 2.0*cm, 1.7*cm])
            table.setStyle(TableStyle([
                ('GRID', (0,0), (-1,-1), 1, colors.black),
                ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
                ('ALIGN', (1,0), (-1,-1), 'CENTER'),
                ('FONT', (0,0), (-1,0), 'Helvetica-Bold'),
                ('FONTSIZE', (0,0), (-1,-1), 9),
            ]))

            table_height = len(data) * 0.55 * cm
            table.wrapOn(c, width, height)
            table.drawOn(c, 1.5 * cm, y_pos - table_height)

            return y_pos - table_height - 0.6 * cm

        y = draw_subject_table("Hadiya (Islamic) Subjects", report['hadiya_subjects'], y)
        y = draw_subject_table("Division Specific Subjects", report['division_subjects'], y)

        if not report['hadiya_subjects'] and not report['division_subjects'] and report['mark_entries']:
            y = draw_subject_table("Subject Marks", list(report['mark_entries']), y)

        y -= 1.2 * cm
        c.setFont("Helvetica-Bold", 10)
        c.drawString(2 * cm, y, "Parent / Guardian Signature:")
        c.drawString(width / 2 + 1 * cm, y, "Principal / Head Signature:")

        y -= 0.8 * cm
        c.line(2 * cm, y, width / 2 - 1 * cm, y)
        c.line(width / 2 + 1 * cm, y, width - 2 * cm, y)

        c.showPage()

    c.save()
    return response


@role_required(['admin', 'teacher', 'student'])
def single_progress_report_pdf(request, pk):
    """Generate and download a clean PDF progress report dynamically for a student"""
    if Student.objects.filter(pk=pk).exists():
        student = Student.objects.get(pk=pk)
    elif ProgressReport.objects.filter(pk=pk).exists():
        report_obj = ProgressReport.objects.get(pk=pk)
        student = report_obj.student
    else:
        student = get_object_or_404(Student, pk=pk)

    exam_type_id = request.GET.get('exam_type')
    if exam_type_id:
        exam_type = ExamType.objects.filter(id=exam_type_id).first()
    elif 'report_obj' in locals() and report_obj.exam_type:
        exam_type = report_obj.exam_type
    else:
        exam_type = ExamType.objects.first()

    if hasattr(request.user, 'profile') and request.user.profile.role == 'student':
        if exam_type and not exam_type.is_published:
            messages.error(request, "Results for this exam have not been published yet.")
            return redirect('students:home')
        if not request.user.profile.student_record or request.user.profile.student_record != student:
            messages.error(request, "You do not have permission to view other students' progress reports.")
            return redirect('students:home')

    report = get_dynamic_student_progress(student, exam_type)

    response = HttpResponse(content_type='application/pdf')
    clean_id = str(student.student_id).replace('/', '_').replace('\\', '_')
    response['Content-Disposition'] = f'attachment; filename="progress_report_{clean_id}.pdf"'

    c = canvas.Canvas(response, pagesize=A4)
    width, height = A4

    y = height - 2 * cm

    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(width / 2, y, "HAMDA INTERNATIONAL CAMPUS")
    y -= 0.7 * cm

    exam_title = exam_type.name.upper() if exam_type else "EXAMINATION"
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(width / 2, y, f"{exam_title} - PROGRESS REPORT")
    y -= 0.8 * cm

    c.setLineWidth(1)
    c.line(2 * cm, y, width - 2 * cm, y)
    y -= 0.8 * cm

    c.setFont("Helvetica", 11)
    grade_str = report['enrollment'].grade.name if report['enrollment'] and report['enrollment'].grade else '-'
    div_str = report['enrollment'].division.name if report['enrollment'] and report['enrollment'].division else '-'
    year_str = report['enrollment'].academic_year.name if report['enrollment'] and report['enrollment'].academic_year else '-'

    c.drawString(2 * cm, y, f"Student ID : {student.student_id}")
    c.drawString(width / 2 + 1 * cm, y, f"Exam : {exam_type.name if exam_type else '-'}")
    y -= 0.6 * cm
    c.drawString(2 * cm, y, f"Name       : {student.full_name}")
    c.drawString(width / 2 + 1 * cm, y, f"Academic Year : {year_str}")
    y -= 0.6 * cm
    c.drawString(2 * cm, y, f"Grade      : {grade_str}")
    c.drawString(width / 2 + 1 * cm, y, f"Division   : {div_str}")
    y -= 1 * cm

    c.setFont("Helvetica-Bold", 12)
    c.drawString(2 * cm, y, "Overall Performance")
    y -= 0.4 * cm

    overall_table = Table(
        [
            ["Total Marks", "Percentage", "Grade", "Status"],
            [
                f"{report['total_marks_obtained']}/{report['total_max_marks']}" if report['has_marks'] else "-",
                f"{report['overall_percentage']:.2f}%" if report['has_marks'] else "-",
                report['overall_grade'],
                "Marks Entered" if report['has_marks'] else "Pending"
            ]
        ],
        colWidths=[4 * cm] * 4
    )

    overall_table.setStyle(TableStyle([
        ('GRID', (0,0), (-1,-1), 1, colors.black),
        ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
        ('ALIGN', (0,0), (-1,-1), 'CENTER'),
        ('FONT', (0,0), (-1,0), 'Helvetica-Bold'),
    ]))

    overall_table.wrapOn(c, width, height)
    overall_table.drawOn(c, 2 * cm, y - 1.5 * cm)
    y -= 2.5 * cm

    def draw_subject_table(title, entries, y_pos):
        if not entries:
            return y_pos

        c.setFont("Helvetica-Bold", 11)
        c.drawString(1.5 * cm, y_pos, title)
        y_pos -= 0.4 * cm

        data = [["Subject", "Obtained", "Max", "Pass", "Percentage", "Result", "Grade"]]

        for e in entries:
            m_str = "AB" if getattr(e, 'is_absent', False) or e.grade_letter == 'AB' else f"{e.marks_obtained:.0f}"
            max_str = f"{e.max_marks:.0f}" if hasattr(e, 'max_marks') else "-"
            pass_str = f"{e.pass_marks:.0f}" if hasattr(e, 'pass_marks') and e.pass_marks else "-"
            pct_str = "ABSENT" if getattr(e, 'is_absent', False) or e.grade_letter == 'AB' else f"{e.percentage:.1f}%"
            res_str = "PASS" if getattr(e, 'is_passed', False) else "FAIL"

            data.append([
                e.subject.name,
                m_str,
                max_str,
                pass_str,
                pct_str,
                res_str,
                e.grade_letter
            ])

        table = Table(data, colWidths=[5.5*cm, 2.2*cm, 2.0*cm, 2.0*cm, 2.6*cm, 2.0*cm, 1.7*cm])
        table.setStyle(TableStyle([
            ('GRID', (0,0), (-1,-1), 1, colors.black),
            ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
            ('ALIGN', (1,0), (-1,-1), 'CENTER'),
            ('FONT', (0,0), (-1,0), 'Helvetica-Bold'),
            ('FONTSIZE', (0,0), (-1,-1), 9),
        ]))

        table_height = len(data) * 0.55 * cm
        table.wrapOn(c, width, height)
        table.drawOn(c, 1.5 * cm, y_pos - table_height)

        return y_pos - table_height - 0.6 * cm

    y = draw_subject_table("Hadiya (Islamic) Subjects", report['hadiya_subjects'], y)
    y = draw_subject_table("Division Specific Subjects", report['division_subjects'], y)

    if not report['hadiya_subjects'] and not report['division_subjects'] and report['mark_entries']:
        y = draw_subject_table("Subject Marks", list(report['mark_entries']), y)

    y -= 1.2 * cm
    c.setFont("Helvetica-Bold", 10)
    c.drawString(2 * cm, y, "Parent / Guardian Signature:")
    c.drawString(width / 2 + 1 * cm, y, "Principal / Head Signature:")

    y -= 0.8 * cm
    c.line(2 * cm, y, width / 2 - 1 * cm, y)
    c.line(width / 2 + 1 * cm, y, width - 2 * cm, y)

    c.showPage()
    c.save()
    return response


@role_required(['admin', 'teacher', 'student'])
def acknowledgement_certificate(request, pk=None):
    """Generate and view Student Bonafide / Acknowledgement Certificate"""
    selected_student = None
    if pk:
        selected_student = get_object_or_404(Student, pk=pk)
    else:
        student_id = request.GET.get('student')
        if student_id:
            selected_student = Student.objects.filter(pk=student_id).first()

    is_student = hasattr(request.user, 'profile') and request.user.profile.role == 'student'
    if is_student:
        if not request.user.profile.student_record:
            messages.error(request, "Student record not found.")
            return redirect('students:home')
        selected_student = request.user.profile.student_record

    purpose = request.GET.get('purpose', 'Official Purposes').strip()

    active_year = AcademicYear.objects.filter(is_active=True).first()
    if not active_year:
        active_year = AcademicYear.objects.order_by('-start_date').first()

    enrollment = None
    if selected_student:
        enrollment = Enrollment.objects.filter(student=selected_student, academic_year=active_year).select_related('grade', 'division', 'section', 'academic_year').first()
        if not enrollment:
            enrollment = Enrollment.objects.filter(student=selected_student).select_related('grade', 'division', 'section', 'academic_year').order_by('-academic_year__start_date').first()

    all_students = Student.objects.filter(is_active=True).order_by('first_name', 'last_name')

    context = {
        'selected_student': selected_student,
        'enrollment': enrollment,
        'all_students': all_students,
        'active_year': active_year,
        'purpose': purpose,
        'today_date': date.today(),
        'certificate_no': f"MHWC/CERT/{date.today().strftime('%Y%m')}/{selected_student.id}" if selected_student else "MHWC/CERT/SAMPLE"
    }
    return render(request, 'students/acknowledgement_certificate.html', context)


@role_required(['admin', 'teacher', 'student'])
def acknowledgement_certificate_pdf(request, pk):
    """Generate official downloadable PDF Acknowledgement Certificate for a student"""
    student = get_object_or_404(Student, pk=pk)

    if hasattr(request.user, 'profile') and request.user.profile.role == 'student':
        if not request.user.profile.student_record or request.user.profile.student_record != student:
            messages.error(request, "You do not have permission to download other students' certificates.")
            return redirect('students:home')

    purpose = request.GET.get('purpose', 'Official Purposes').strip()

    active_year = AcademicYear.objects.filter(is_active=True).first()
    enrollment = Enrollment.objects.filter(student=student, academic_year=active_year).select_related('grade', 'division', 'academic_year').first()
    if not enrollment:
        enrollment = Enrollment.objects.filter(student=student).select_related('grade', 'division', 'academic_year').order_by('-academic_year__start_date').first()

    response = HttpResponse(content_type='application/pdf')
    clean_id = str(student.student_id).replace('/', '_').replace('\\', '_')
    response['Content-Disposition'] = f'attachment; filename="bonafide_certificate_{clean_id}.pdf"'

    c = canvas.Canvas(response, pagesize=A4)
    width, height = A4

    # Border frame around certificate page
    c.setLineWidth(2)
    c.setStrokeColor(colors.HexColor('#0f172a'))
    c.rect(1.5 * cm, 1.5 * cm, width - 3 * cm, height - 3 * cm)

    c.setLineWidth(0.5)
    c.setStrokeColor(colors.HexColor('#64748b'))
    c.rect(1.7 * cm, 1.7 * cm, width - 3.4 * cm, height - 3.4 * cm)

    y = height - 3 * cm

    # Header
    c.setFont("Helvetica-Bold", 16)
    c.setFillColor(colors.HexColor('#0f172a'))
    c.drawCentredString(width / 2, y, "HAMDA INTERNATIONAL CAMPUS")
    y -= 0.6 * cm

    c.setFont("Helvetica", 10)
    c.setFillColor(colors.HexColor('#475569'))
    c.drawCentredString(width / 2, y, "THAZHAPRA, KERALA - INDIA")
    y -= 0.4 * cm
    c.drawCentredString(width / 2, y, "Affiliated Educational Institution")
    y -= 0.8 * cm

    c.setLineWidth(1)
    c.setStrokeColor(colors.HexColor('#0f172a'))
    c.line(2.5 * cm, y, width - 2.5 * cm, y)
    y -= 0.8 * cm

    # Cert No & Date
    cert_no = f"Ref No: MHWC/CERT/{date.today().strftime('%Y%m')}/{student.id}"
    date_str = f"Date: {date.today().strftime('%d-%b-%Y')}"

    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(colors.HexColor('#0f172a'))
    c.drawString(2.5 * cm, y, cert_no)
    c.drawRightString(width - 2.5 * cm, y, date_str)
    y -= 1.5 * cm

    # Certificate Title
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(width / 2, y, "STUDY ACKNOWLEDGEMENT CERTIFICATE")
    y -= 0.3 * cm

    title_w = c.stringWidth("STUDY ACKNOWLEDGEMENT CERTIFICATE", "Helvetica-Bold", 13)
    c.line(width / 2 - title_w / 2, y, width / 2 + title_w / 2, y)
    y -= 1.5 * cm

    # Wording
    c.setFont("Helvetica-Bold", 10)
    c.drawString(2.5 * cm, y, "TO WHOMSOEVER IT MAY CONCERN")
    y -= 0.8 * cm

    grade_name = enrollment.grade.name if enrollment and enrollment.grade else "N/A"
    div_name = f" - {enrollment.division.name}" if enrollment and enrollment.division else ""
    year_name = enrollment.academic_year.name if enrollment and enrollment.academic_year else "Current Academic Year"

    p1 = f"This is to certify that <b>{student.full_name}</b> (Student ID: <b>{student.student_id}</b>) is a bonafide student of Hamda International Campus."
    p2 = f"She is currently enrolled and pursuing her studies in <b>{grade_name}{div_name}</b> during the academic year <b>{year_name}</b>."
    p3 = f"As per our institutional records, her conduct and character have been good throughout her period of study."
    p4 = f"This acknowledgement certificate is issued upon her request for the purpose of <b>{purpose}</b>."

    styles = getSampleStyleSheet()
    normal_style = ParagraphStyle(
        'CertBody',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=11,
        leading=18,
        textColor=colors.HexColor('#0f172a'),
        alignment=4
    )

    full_text = f"{p1} {p2} {p3}<br/><br/>{p4}"
    para = Paragraph(full_text, normal_style)

    w, h = para.wrap(width - 5 * cm, height)
    para.drawOn(c, 2.5 * cm, y - h)
    y = y - h - 4 * cm

    # Signatures
    c.setFont("Helvetica-Bold", 10)
    c.setFillColor(colors.HexColor('#0f172a'))
    c.drawString(2.5 * cm, y, "Prepared / Verified By")
    c.drawRightString(width - 2.5 * cm, y, "Principal / Head of Institution")

    y -= 0.4 * cm
    c.setFont("Helvetica", 9)
    c.setFillColor(colors.HexColor('#64748b'))
    c.drawString(2.5 * cm, y, "College Office")
    c.drawRightString(width - 2.5 * cm, y, "Hamda International Campus")

    c.showPage()
    c.save()
    return response

from datetime import date
import calendar
from django.shortcuts import render
from students.models import Student
from .models import Attendance
from students.models import Holiday



@role_required(['admin', 'teacher'])
def attendance_update_tracking(request):
    """
    Monthly Attendance Update Tracking
    (Classroom-wise audit page)
    """

    today = date.today()
    month = int(request.GET.get('month', today.month))
    year = int(request.GET.get('year', today.year))

    days_in_month = calendar.monthrange(year, month)[1]
    month_days = list(range(1, days_in_month + 1))

    active_year = AcademicYear.objects.filter(is_active=True).first()
    
    class_divisions = (
        Enrollment.objects
        .filter(academic_year=active_year)
        .exclude(grade__isnull=True)
        .values('grade_id', 'grade__name', 'grade__order', 'grade__section__name', 'division_id', 'division__name')
        .distinct()
        .order_by('grade__order', 'grade__name', 'division__name')
    )

    attendance_matrix = []

    for cd in class_divisions:
        row = {
            'section': cd['grade__section__name'] or 'General',
            'grade': cd['grade__name'],
            'grade_id': cd['grade_id'],
            'division': cd['division__name'] or 'All',
            'division_id': cd['division_id'],
            'days': []
        }

        for d in month_days:
            current_date = date(year, month, d)
            weekday = current_date.weekday()
            grade_id = cd['grade_id']
            manual_holiday = Holiday.objects.filter(date=current_date).filter(
                Q(grades__isnull=True) | Q(grades__id=grade_id)
            ).first()

            is_manual_holiday = manual_holiday is not None and not manual_holiday.is_working_day
            is_working_override = manual_holiday is not None and manual_holiday.is_working_day
            holiday_title = manual_holiday.title if manual_holiday else ''

            # Holiday logic
            is_sunday = weekday == 6
            is_second_saturday = (weekday == 5 and 8 <= d <= 14)

            is_holiday = (is_sunday or is_second_saturday or is_manual_holiday) and not is_working_override

            recorded = False
            if not is_holiday:
                att_filter = {
                    'enrollment__grade_id': cd['grade_id'],
                    'enrollment__academic_year': active_year,
                    'date': current_date
                }
                if cd['division_id']:
                    att_filter['enrollment__division_id'] = cd['division_id']
                recorded = Attendance.objects.filter(**att_filter).exists()

            row['days'].append({
                'day': d,
                'recorded': recorded,
                'is_holiday': is_holiday,
                'holiday_type': (
                    holiday_title if is_manual_holiday
                    else 'Sunday' if is_sunday
                    else 'Second Saturday' if is_second_saturday
                    else ''
                )
            })


        attendance_matrix.append(row)

    MONTH_CHOICES = [
        (1, 'January'), (2, 'February'), (3, 'March'),
        (4, 'April'), (5, 'May'), (6, 'June'),
        (7, 'July'), (8, 'August'), (9, 'September'),
        (10, 'October'), (11, 'November'), (12, 'December'),
    ]

    CURRENT_YEAR = date.today().year
    YEAR_CHOICES = list(range(CURRENT_YEAR - 3, CURRENT_YEAR + 2))


    context = {
        'attendance_matrix': attendance_matrix,
        'month_days': month_days,
        'selected_month': month,
        'selected_year': year,
        'month_choices': MONTH_CHOICES,
        'year_choices': YEAR_CHOICES,
    }

    return render(request, 'students/attendance_update_tracking.html', context)
from django.contrib.auth.decorators import login_required


@role_required(['admin', 'teacher'])
def attendance_class_detail(request, grade_id, division_id):
    """
    Shows a list of students for a specific grade and division,
    along with their total attendance count and percentage.
    """
    import calendar
    from datetime import datetime

    try:
        if division_id == 0:
            division = None
        else:
            division = Division.objects.get(id=division_id)
    except Division.DoesNotExist:
        messages.error(request, "Division not found.")
        return redirect('students:attendance_list')

    active_year = AcademicYear.objects.filter(is_active=True).first()
    grade = Grade.objects.filter(id=grade_id).first()
    if not grade:
        messages.error(request, "Class/Grade not found.")
        return redirect('students:attendance_list')
    section_id = request.GET.get('section')
    
    if division:
        enrollments = Enrollment.objects.filter(grade_id=grade_id, division=division, student__is_active=True)
    else:
        enrollments = Enrollment.objects.filter(grade_id=grade_id, division__isnull=True, student__is_active=True)
        
    if active_year and enrollments.filter(academic_year=active_year).exists():
        enrollments = enrollments.filter(academic_year=active_year)

    enrollments = enrollments.select_related('student', 'section').order_by('student__first_name', 'student__last_name')
        
    section = None
    if section_id and str(section_id).strip() not in ['', 'None']:
        enrollments = enrollments.filter(section_id=section_id)
        section = Section.objects.filter(id=section_id).first()
    
    # Month Filter Handling
    month_filter = request.GET.get('month_filter', '').strip()
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()
    specified_month_name = None

    if month_filter:
        try:
            m_year, m_month = map(int, month_filter.split('-'))
            _, last_day = calendar.monthrange(m_year, m_month)
            date_from = f"{m_year:04d}-{m_month:02d}-01"
            date_to = f"{m_year:04d}-{m_month:02d}-{last_day:02d}"
            specified_month_name = datetime(m_year, m_month, 1).strftime('%B %Y').upper()
        except Exception:
            pass
    elif date_from and date_to:
        try:
            d1 = datetime.strptime(date_from, '%Y-%m-%d')
            d2 = datetime.strptime(date_to, '%Y-%m-%d')
            if d1.month == d2.month and d1.year == d2.year:
                specified_month_name = d1.strftime('%B %Y').upper()
        except Exception:
            pass

    grade_session_start = grade.session_start_date if grade and grade.session_start_date else (active_year.start_date if active_year else None)
    effective_date_from = date_from or (grade_session_start.isoformat() if grade_session_start else None)
    
    # Pre-fetch holiday dates in range to optimize performance
    class_attendances = Attendance.objects.filter(enrollment__grade_id=grade_id)
    if division:
        class_attendances = class_attendances.filter(enrollment__division=division)
    else:
        class_attendances = class_attendances.filter(enrollment__division__isnull=True)
        
    if effective_date_from:
        class_attendances = class_attendances.filter(date__gte=effective_date_from)
    if date_to:
        class_attendances = class_attendances.filter(date__lte=date_to)
        
    dates = list(class_attendances.values_list('date', flat=True))
    h_dates = get_holiday_dates(min(dates), max(dates)) if dates else set()
    
    today = timezone.now().date()
    today_attendances = Attendance.objects.filter(enrollment__in=enrollments, date=today)
    today_status_map = {att.enrollment_id: att.status for att in today_attendances}
    
    student_stats = []
    for enrollment in enrollments:
        attendances = Attendance.objects.filter(enrollment=enrollment)
        
        if effective_date_from:
            attendances = attendances.filter(date__gte=effective_date_from)
        if date_to:
            attendances = attendances.filter(date__lte=date_to)
            
        stats_attendances = attendances.exclude(date__in=h_dates, status='absent')
        
        total_days = stats_attendances.count()
        present_count = stats_attendances.filter(status='present').count()
        late_count = stats_attendances.filter(status='late').count()
        excused_count = stats_attendances.filter(status='excused').count()
        absent_count = stats_attendances.filter(status='absent').count()
        
        attended_count = present_count + late_count + excused_count
        
        percentage = 0
        if total_days > 0:
            percentage = round((attended_count / total_days) * 100, 2)
            
        today_status = today_status_map.get(enrollment.id, 'not_marked')
            
        student_stats.append({
            'student': enrollment.student,
            'enrollment': enrollment,
            'total_days': total_days,
            'present_count': present_count,
            'late_count': late_count,
            'excused_count': excused_count,
            'absent_count': absent_count,
            'percentage': percentage,
            'today_status': today_status
        })

    context = {
        'grade': grade,
        'division': division,
        'student_stats': student_stats,
        'section': section,
        'section_id': section_id or '',
        'specified_month_name': specified_month_name,
        'active_year': active_year,
        'session_start': grade_session_start,
        'current_filters': {
            'month_filter': month_filter or '',
            'date_from': date_from or '',
            'date_to': date_to or '',
        }
    }
    return render(request, 'students/attendance_class_detail.html', context)


@role_required(['admin', 'teacher'])
def cumulative_attendance_pdf(request, grade_id, division_id):
    """
    Generates a minimal black & white PDF download for Cumulative Student Attendance.
    """
    import calendar
    from datetime import datetime

    try:
        if division_id == 0:
            division = None
        else:
            division = Division.objects.get(id=division_id)
    except Division.DoesNotExist:
        messages.error(request, "Division not found.")
        return redirect('students:attendance_list')

    active_year = AcademicYear.objects.filter(is_active=True).first()
    grade = Grade.objects.filter(id=grade_id).first()
    if not grade:
        messages.error(request, "Class/Grade not found.")
        return redirect('students:attendance_list')
    section_id = request.GET.get('section')

    if division:
        enrollments = Enrollment.objects.filter(grade_id=grade_id, division=division, student__is_active=True)
    else:
        enrollments = Enrollment.objects.filter(grade_id=grade_id, division__isnull=True, student__is_active=True)

    if active_year and enrollments.filter(academic_year=active_year).exists():
        enrollments = enrollments.filter(academic_year=active_year)

    enrollments = enrollments.select_related('student', 'section').order_by('student__first_name', 'student__last_name')

    section = None
    if section_id and str(section_id).strip() not in ['', 'None']:
        enrollments = enrollments.filter(section_id=section_id)
        section = Section.objects.filter(id=section_id).first()

    # Month Filter Handling
    month_filter = request.GET.get('month_filter', '').strip()
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()
    specified_month_name = None

    if month_filter:
        try:
            m_year, m_month = map(int, month_filter.split('-'))
            _, last_day = calendar.monthrange(m_year, m_month)
            date_from = f"{m_year:04d}-{m_month:02d}-01"
            date_to = f"{m_year:04d}-{m_month:02d}-{last_day:02d}"
            specified_month_name = datetime(m_year, m_month, 1).strftime('%B %Y').upper()
        except Exception:
            pass
    elif date_from and date_to:
        try:
            d1 = datetime.strptime(date_from, '%Y-%m-%d')
            d2 = datetime.strptime(date_to, '%Y-%m-%d')
            if d1.month == d2.month and d1.year == d2.year:
                specified_month_name = d1.strftime('%B %Y').upper()
        except Exception:
            pass

    grade_session_start = grade.session_start_date if grade and grade.session_start_date else (active_year.start_date if active_year else None)
    effective_date_from = date_from or (grade_session_start.isoformat() if grade_session_start else None)

    class_attendances = Attendance.objects.filter(enrollment__grade_id=grade_id)
    if division:
        class_attendances = class_attendances.filter(enrollment__division=division)
    else:
        class_attendances = class_attendances.filter(enrollment__division__isnull=True)

    if effective_date_from:
        class_attendances = class_attendances.filter(date__gte=effective_date_from)
    if date_to:
        class_attendances = class_attendances.filter(date__lte=date_to)

    dates = list(class_attendances.values_list('date', flat=True))
    h_dates = get_holiday_dates(min(dates), max(dates)) if dates else set()

    student_stats = []
    for enrollment in enrollments:
        attendances = Attendance.objects.filter(enrollment=enrollment)
        if effective_date_from:
            attendances = attendances.filter(date__gte=effective_date_from)
        if date_to:
            attendances = attendances.filter(date__lte=date_to)

        stats_attendances = attendances.exclude(date__in=h_dates, status='absent')
        total_days = stats_attendances.count()
        present_count = stats_attendances.filter(status='present').count()
        late_count = stats_attendances.filter(status='late').count()
        excused_count = stats_attendances.filter(status='excused').count()
        absent_count = stats_attendances.filter(status='absent').count()

        attended_count = present_count + late_count + excused_count
        percentage = 0
        if total_days > 0:
            percentage = round((attended_count / total_days) * 100, 2)

        student_stats.append({
            'student_id': enrollment.student.student_id,
            'full_name': enrollment.student.full_name,
            'total_days': total_days,
            'present_count': present_count,
            'absent_count': absent_count,
            'late_excused': f"{late_count} / {excused_count}",
            'percentage': f"{percentage}%"
        })

    # Build PDF Response
    response = HttpResponse(content_type='application/pdf')
    clean_grade_name = grade.name.replace(' ', '_')
    clean_div_name = division.name if division else 'NoDiv'
    filename = f"cumulative_attendance_{clean_grade_name}_{clean_div_name}.pdf"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    doc = SimpleDocTemplate(
        response,
        pagesize=A4,
        rightMargin=1.2*cm, leftMargin=1.2*cm,
        topMargin=1.2*cm, bottomMargin=1.2*cm
    )

    styles = getSampleStyleSheet()
    inst_style = ParagraphStyle(
        'InstStyle',
        parent=styles['Heading1'],
        fontName='Helvetica-Bold',
        fontSize=14,
        alignment=1,
        spaceAfter=3
    )
    title_style = ParagraphStyle(
        'TitleStyle',
        parent=styles['Heading2'],
        fontName='Helvetica-Bold',
        fontSize=12,
        alignment=1,
        spaceAfter=4
    )
    month_style = ParagraphStyle(
        'MonthStyle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=10.5,
        alignment=1,
        spaceAfter=3
    )
    sub_style = ParagraphStyle(
        'SubStyle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=9.5,
        alignment=1,
        spaceAfter=3
    )
    meta_style = ParagraphStyle(
        'MetaStyle',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5,
        alignment=1,
        spaceAfter=10
    )

    elements = []

    # Title & Subtitles
    elements.append(Paragraph("HAMDA INTERNATIONAL CAMPUS", inst_style))
    elements.append(Paragraph("STUDENT CUMULATIVE ATTENDANCE REPORT", title_style))
    
    if specified_month_name:
        elements.append(Paragraph(f"MONTH: {specified_month_name}", month_style))

    sec_prefix = f"{section.name} - " if section else ""
    div_suffix = division.name if division else "No Division"
    year_suffix = f" | Academic Year: {active_year.name}" if active_year else ""
    elements.append(Paragraph(f"Class: {sec_prefix}{grade.name} - {div_suffix}{year_suffix}", sub_style))

    p_from = date_from or "Session Start"
    p_to = date_to or "Today"
    elements.append(Paragraph(f"Period: {p_from} to {p_to} | Total Enrolled Students: {len(student_stats)}", meta_style))

    # Table
    table_data = [
        ["Sl", "Student ID", "Student Name", "Total Days", "Present", "Absent", "Late/Excused", "Attendance %"]
    ]

    for idx, stat in enumerate(student_stats, 1):
        table_data.append([
            str(idx),
            stat['student_id'],
            stat['full_name'],
            str(stat['total_days']),
            str(stat['present_count']),
            str(stat['absent_count']),
            stat['late_excused'],
            stat['percentage']
        ])

    col_widths = [0.8*cm, 2.3*cm, 5.7*cm, 2.0*cm, 1.8*cm, 1.8*cm, 2.2*cm, 2.0*cm]
    t = Table(table_data, colWidths=col_widths, repeatRows=1)
    t.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#f2f2f2')),
        ('TEXTCOLOR', (0,0), (-1,-1), colors.black),
        ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
        ('FONTSIZE', (0,0), (-1,-1), 8.5),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('ALIGN', (0,0), (1,-1), 'CENTER'),
        ('ALIGN', (2,0), (2,-1), 'LEFT'),
        ('ALIGN', (3,0), (-1,-1), 'CENTER'),
        ('GRID', (0,0), (-1,-1), 0.5, colors.black),
    ]))
    elements.append(t)
    elements.append(Spacer(1, 1.2*cm))

    # Signatures
    footer_data = [
        ["_________________________", "_________________________", "Date: __________________"],
        ["Class Teacher Signature", "Principal / Headmaster", ""]
    ]
    f_table = Table(footer_data, colWidths=[6.2*cm, 6.2*cm, 6.2*cm])
    f_table.setStyle(TableStyle([
        ('FONTNAME', (0,0), (-1,-1), 'Helvetica-Bold'),
        ('FONTSIZE', (0,0), (-1,-1), 9),
        ('ALIGN', (0,0), (0,-1), 'LEFT'),
        ('ALIGN', (1,0), (1,-1), 'CENTER'),
        ('ALIGN', (2,0), (2,-1), 'RIGHT'),
        ('VALIGN', (0,0), (-1,-1), 'BOTTOM'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 2),
    ]))
    doc.build(elements)
    return response


@role_required(['admin', 'teacher'])
def all_classes_cumulative_pdf(request):
    """
    Generates a single bulk PDF containing cumulative attendance reports
    for ALL classes/divisions, separated by PageBreaks so each class starts on a new page.
    """
    import calendar
    from datetime import datetime

    active_year = AcademicYear.objects.filter(is_active=True).first()
    section_id = request.GET.get('section')

    month_filter = request.GET.get('month_filter', '').strip()
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()
    specified_month_name = None

    if month_filter:
        try:
            m_year, m_month = map(int, month_filter.split('-'))
            _, last_day = calendar.monthrange(m_year, m_month)
            date_from = f"{m_year:04d}-{m_month:02d}-01"
            date_to = f"{m_year:04d}-{m_month:02d}-{last_day:02d}"
            specified_month_name = datetime(m_year, m_month, 1).strftime('%B %Y').upper()
        except Exception:
            pass
    elif date_from and date_to:
        try:
            d1 = datetime.strptime(date_from, '%Y-%m-%d')
            d2 = datetime.strptime(date_to, '%Y-%m-%d')
            if d1.month == d2.month and d1.year == d2.year:
                specified_month_name = d1.strftime('%B %Y').upper()
        except Exception:
            pass

    response = HttpResponse(content_type='application/pdf')
    month_slug = specified_month_name.replace(' ', '_').lower() if specified_month_name else 'all'
    filename = f"all_classes_cumulative_attendance_{month_slug}.pdf"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    doc = SimpleDocTemplate(
        response,
        pagesize=A4,
        rightMargin=1.2*cm, leftMargin=1.2*cm,
        topMargin=1.2*cm, bottomMargin=1.2*cm
    )

    styles = getSampleStyleSheet()
    inst_style = ParagraphStyle(
        'InstStyle',
        parent=styles['Heading1'],
        fontName='Helvetica-Bold',
        fontSize=14,
        alignment=1,
        spaceAfter=3
    )
    title_style = ParagraphStyle(
        'TitleStyle',
        parent=styles['Heading2'],
        fontName='Helvetica-Bold',
        fontSize=12,
        alignment=1,
        spaceAfter=4
    )
    month_style = ParagraphStyle(
        'MonthStyle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=10.5,
        alignment=1,
        spaceAfter=3
    )
    sub_style = ParagraphStyle(
        'SubStyle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=9.5,
        alignment=1,
        spaceAfter=3
    )
    meta_style = ParagraphStyle(
        'MetaStyle',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5,
        alignment=1,
        spaceAfter=10
    )

    elements = []

    # Get distinct active class/division combinations
    combos = (
        Enrollment.objects
        .filter(student__is_active=True)
        .values('grade_id', 'division_id')
        .distinct()
        .order_by('grade__order', 'grade__name', 'division__name')
    )

    class_count = 0

    for combo in combos:
        if not combo['grade_id']:
            continue
        grade = Grade.objects.filter(id=combo['grade_id']).first()
        if not grade:
            continue
        division = Division.objects.filter(id=combo['division_id']).first() if combo['division_id'] else None

        if division:
            enrollments = Enrollment.objects.filter(grade=grade, division=division, student__is_active=True)
        else:
            enrollments = Enrollment.objects.filter(grade=grade, division__isnull=True, student__is_active=True)

        if active_year and enrollments.filter(academic_year=active_year).exists():
            enrollments = enrollments.filter(academic_year=active_year)

        if section_id and str(section_id).strip() not in ['', 'None']:
            enrollments = enrollments.filter(section_id=section_id)

        if not enrollments.exists():
            continue

        enrollments = enrollments.select_related('student', 'section').order_by('student__first_name', 'student__last_name')
        section_obj = enrollments.first().section if enrollments.exists() else None

        grade_session_start = grade.session_start_date if grade and grade.session_start_date else (active_year.start_date if active_year else None)
        effective_date_from = date_from or (grade_session_start.isoformat() if grade_session_start else None)

        class_attendances = Attendance.objects.filter(enrollment__grade=grade)
        if division:
            class_attendances = class_attendances.filter(enrollment__division=division)
        else:
            class_attendances = class_attendances.filter(enrollment__division__isnull=True)

        if effective_date_from:
            class_attendances = class_attendances.filter(date__gte=effective_date_from)
        if date_to:
            class_attendances = class_attendances.filter(date__lte=date_to)

        dates = list(class_attendances.values_list('date', flat=True))
        h_dates = get_holiday_dates(min(dates), max(dates)) if dates else set()

        student_stats = []
        for enrollment in enrollments:
            attendances = Attendance.objects.filter(enrollment=enrollment)
            if effective_date_from:
                attendances = attendances.filter(date__gte=effective_date_from)
            if date_to:
                attendances = attendances.filter(date__lte=date_to)

            stats_attendances = attendances.exclude(date__in=h_dates, status='absent')
            total_days = stats_attendances.count()
            present_count = stats_attendances.filter(status='present').count()
            late_count = stats_attendances.filter(status='late').count()
            excused_count = stats_attendances.filter(status='excused').count()
            absent_count = stats_attendances.filter(status='absent').count()

            attended_count = present_count + late_count + excused_count
            percentage = 0
            if total_days > 0:
                percentage = round((attended_count / total_days) * 100, 2)

            student_stats.append({
                'student_id': enrollment.student.student_id,
                'full_name': enrollment.student.full_name,
                'total_days': total_days,
                'present_count': present_count,
                'absent_count': absent_count,
                'late_excused': f"{late_count} / {excused_count}",
                'percentage': f"{percentage}%"
            })

        if class_count > 0:
            elements.append(PageBreak())

        class_count += 1

        elements.append(Paragraph("HAMDA INTERNATIONAL CAMPUS", inst_style))
        elements.append(Paragraph("STUDENT CUMULATIVE ATTENDANCE REPORT", title_style))
        
        if specified_month_name:
            elements.append(Paragraph(f"MONTH: {specified_month_name}", month_style))

        sec_prefix = f"{section_obj.name} - " if section_obj else ""
        div_suffix = division.name if division else "No Division"
        year_suffix = f" | Academic Year: {active_year.name}" if active_year else ""
        elements.append(Paragraph(f"Class: {sec_prefix}{grade.name} - {div_suffix}{year_suffix}", sub_style))

        p_from = date_from or "Session Start"
        p_to = date_to or "Today"
        elements.append(Paragraph(f"Period: {p_from} to {p_to} | Total Enrolled Students: {len(student_stats)}", meta_style))

        table_data = [
            ["Sl", "Student ID", "Student Name", "Total Days", "Present", "Absent", "Late/Excused", "Attendance %"]
        ]

        for idx, stat in enumerate(student_stats, 1):
            table_data.append([
                str(idx),
                stat['student_id'],
                stat['full_name'],
                str(stat['total_days']),
                str(stat['present_count']),
                str(stat['absent_count']),
                stat['late_excused'],
                stat['percentage']
            ])

        col_widths = [0.8*cm, 2.3*cm, 5.7*cm, 2.0*cm, 1.8*cm, 1.8*cm, 2.2*cm, 2.0*cm]
        t = Table(table_data, colWidths=col_widths, repeatRows=1)
        t.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#f2f2f2')),
            ('TEXTCOLOR', (0,0), (-1,-1), colors.black),
            ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
            ('FONTSIZE', (0,0), (-1,-1), 8.5),
            ('BOTTOMPADDING', (0,0), (-1,-1), 4),
            ('TOPPADDING', (0,0), (-1,-1), 4),
            ('ALIGN', (0,0), (1,-1), 'CENTER'),
            ('ALIGN', (2,0), (2,-1), 'LEFT'),
            ('ALIGN', (3,0), (-1,-1), 'CENTER'),
            ('GRID', (0,0), (-1,-1), 0.5, colors.black),
        ]))
        elements.append(t)
        elements.append(Spacer(1, 1.0*cm))

        footer_data = [
            ["_________________________", "_________________________", "Date: __________________"],
            ["Class Teacher Signature", "Principal / Headmaster", ""]
        ]
        f_table = Table(footer_data, colWidths=[6.2*cm, 6.2*cm, 6.2*cm])
        f_table.setStyle(TableStyle([
            ('FONTNAME', (0,0), (-1,-1), 'Helvetica-Bold'),
            ('FONTSIZE', (0,0), (-1,-1), 9),
            ('ALIGN', (0,0), (0,-1), 'LEFT'),
            ('ALIGN', (1,0), (1,-1), 'CENTER'),
            ('ALIGN', (2,0), (2,-1), 'RIGHT'),
            ('VALIGN', (0,0), (-1,-1), 'BOTTOM'),
            ('BOTTOMPADDING', (0,0), (-1,-1), 2),
        ]))
        elements.append(f_table)

    if not elements:
        elements.append(Paragraph("HAMDA INTERNATIONAL CAMPUS", inst_style))
        elements.append(Paragraph("No active classes or student records found.", sub_style))

    doc.build(elements)
    return response


@role_required(['admin', 'teacher', 'student'])
def attendance_student_detail(request, student_id):
    """
    Shows detailed attendance history for a single student.
    Includes academic year switcher, monthly breakdown and date-specific checker.
    """
    # Data isolation for students
    if hasattr(request.user, 'profile') and request.user.profile.role == 'student':
        if not request.user.profile.student_record or request.user.profile.student_record.id != int(student_id):
            messages.error(request, "You do not have permission to view other students' attendance details.")
            return redirect('students:home')
            
    try:
        student = Student.objects.get(id=student_id)
    except Student.DoesNotExist:
        messages.error(request, "Student not found.")
        return redirect('students:attendance_list')

    # All academic years this student was enrolled in, ordered newest first
    all_enrollments = student.enrollments.select_related('academic_year', 'grade', 'division').order_by('-academic_year__start_date')
    all_years = [(e.academic_year, e) for e in all_enrollments]

    # Determine selected year from GET param or default to active year
    selected_year_id = request.GET.get('selected_year')
    active_year = AcademicYear.objects.filter(is_active=True).first()

    if selected_year_id:
        try:
            selected_year_id = int(selected_year_id)
            enrollment = next((e for (ay, e) in all_years if ay.id == selected_year_id), None)
            selected_year = enrollment.academic_year if enrollment else active_year
        except (ValueError, TypeError):
            enrollment = Enrollment.objects.filter(student=student, academic_year=active_year).first()
            selected_year = active_year
    else:
        selected_year = active_year
        enrollment = Enrollment.objects.filter(student=student, academic_year=active_year).first()

    # Use grade's session_start_date if set (limits attendance display to class start)
    grade_obj = enrollment.grade if enrollment else None
    session_start = None
    if grade_obj and grade_obj.session_start_date:
        session_start = grade_obj.session_start_date
    elif selected_year and selected_year.start_date:
        session_start = selected_year.start_date

    # Filter attendance to the selected year's date range
    attendances = Attendance.objects.filter(student=student).order_by('-date')
    if session_start:
        attendances = attendances.filter(date__gte=session_start)
    if selected_year and selected_year.end_date:
        attendances = attendances.filter(date__lte=selected_year.end_date)
    
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    check_date = request.GET.get('check_date')
    
    # For date checker
    check_result = None
    if check_date:
        check_record = Attendance.objects.filter(student=student, date=check_date).first()
        if check_record:
            check_result = {
                'date': check_date,
                'status': check_record.get_status_display(),
                'status_class': check_record.status,
                'marked_by': check_record.marked_by,
                'remarks': check_record.remarks
            }
        else:
             check_result = {
                'date': check_date,
                'status': 'No Record Found',
                'status_class': 'unknown',
                'marked_by': '-',
                'remarks': '-'
             }

    if date_from:
        attendances = attendances.filter(date__gte=date_from)
    if date_to:
        attendances = attendances.filter(date__lte=date_to)

    dates = list(attendances.values_list('date', flat=True))
    h_dates = get_holiday_dates(min(dates), max(dates)) if dates else set()
    stats_attendances = attendances.exclude(date__in=h_dates, status='absent')

    total_days = stats_attendances.count()
    present_count = stats_attendances.filter(status='present').count()
    late_count = stats_attendances.filter(status='late').count()
    excused_count = stats_attendances.filter(status='excused').count()
    absent_count = stats_attendances.filter(status='absent').count()
    
    attended_count = present_count + late_count + excused_count
    percentage = 0
    if total_days > 0:
        percentage = round((attended_count / total_days) * 100, 2)

    context = {
        'student': student,
        'enrollment': enrollment,
        'all_years': all_years,
        'selected_year': selected_year,
        'attendances': attendances,
        'total_days': total_days,
        'present_count': present_count,
        'late_count': late_count,
        'excused_count': excused_count,
        'absent_count': absent_count,
        'percentage': percentage,
        'check_result': check_result,
        'session_start': session_start,
        'current_filters': {
            'date_from': date_from,
            'date_to': date_to,
            'check_date': check_date
        }
    }
    return render(request, 'students/attendance_student_detail.html', context)


# ==========================================
# SECTION MANAGEMENT
# ==========================================

from .models import Section
from .forms import SectionForm

@role_required(['admin'])
def section_list(request):
    """List all sections"""
    sections = Section.objects.all().order_by('order', 'name')
    context = {'sections': sections}
    return render(request, 'students/section_list.html', context)


@role_required(['admin', 'ntstaff'])
def hostel_student_list_view(request):
    """List all students registered to the hostel"""
    if hasattr(request.user, 'profile') and request.user.profile.role == 'student':
        messages.error(request, "Access denied. Students are not allowed to view the hostel student directory.")
        return redirect('students:home')
        
    from django.db.models import Q
    
    students = Student.objects.filter(student_type='hostel', is_active=True).exclude(alumni_record__isnull=False)
    
    search_query = request.GET.get('search', '')
    if search_query:
        students = students.filter(
            Q(student_id__icontains=search_query) |
            Q(first_name__icontains=search_query) |
            Q(last_name__icontains=search_query)
        )
        
    # Calculate current status for each
    away_student_ids = set(HostelMovement.objects.filter(is_returned=False).values_list('student_id', flat=True))
    
    for st in students:
        st.is_away = st.id in away_student_ids
        
    context = {
        'students': students,
        'search_query': search_query
    }
    return render(request, 'students/hostel_student_list.html', context)


@role_required(['admin', 'ntstaff', 'student'])
def hostel_student_detail_view(request, pk):
    """Detailed profile for a specific hostel student"""
    # Data isolation for students
    if hasattr(request.user, 'profile') and request.user.profile.role == 'student':
        if not request.user.profile.student_record or request.user.profile.student_record.id != int(pk):
            from django.contrib import messages
            messages.error(request, "You do not have permission to view other students' hostel details.")
            return redirect('students:home')
    from datetime import datetime, date
    
    student = get_object_or_404(Student, pk=pk, student_type='hostel')
    movements = HostelMovement.objects.filter(student=student).order_by('-departure_date', '-departure_time')
    
    # Calculate historical away days
    total_away_days = 0
    today = timezone.now().date()
    
    for movement in movements:
        end_date = movement.arrival_date if movement.is_returned else today
        start_date = movement.departure_date
        total_away_days += (end_date - start_date).days
        
    # Enrollment baseline (when they joined)
    enroll_date = student.created_at.date()
    total_days_since_enroll = (today - enroll_date).days
    total_present_days = max(0, total_days_since_enroll - total_away_days)
    
    # Check specific date logic
    check_date_str = request.GET.get('check_date')
    check_status = None
    
    if check_date_str:
        try:
            check_date = datetime.strptime(check_date_str, '%Y-%m-%d').date()
            # If the date is before enrollment or after today
            if check_date < enroll_date:
                check_status = "Not Enrolled Yet"
            elif check_date > today:
                check_status = "Future Date"
            else:
                # Find if any movement perfectly covers this date
                was_away = False
                for movement in movements:
                    m_end = movement.arrival_date if movement.is_returned else today
                    if movement.departure_date <= check_date <= m_end:
                        was_away = True
                        break
                check_status = "Away" if was_away else "Present"
        except ValueError:
            pass
            
    is_currently_away = movements.filter(is_returned=False).exists()
    current_away_movement = movements.filter(is_returned=False).first() if is_currently_away else None
    
    context = {
        'student': student,
        'movements': movements,
        'total_away_days': total_away_days,
        'total_present_days': total_present_days,
        'is_currently_away': is_currently_away,
        'current_away_movement': current_away_movement,
        'check_date_str': check_date_str,
        'check_status': check_status
    }
    return render(request, 'students/hostel_student_detail.html', context)


@role_required(['admin'])
def section_create(request):
    """Create a new section"""
    if request.method == 'POST':
        form = SectionForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Section created successfully.')
            return redirect('students:section_list')
    else:
        form = SectionForm()
    
    context = {
        'form': form,
        'title': 'Create Section',
        'is_update': False
    }
    return render(request, 'students/section_form.html', context)


@role_required(['admin'])
def section_update(request, pk):
    """Update an existing section"""
    section = get_object_or_404(Section, pk=pk)
    if request.method == 'POST':
        form = SectionForm(request.POST, instance=section)
        if form.is_valid():
            form.save()
            messages.success(request, 'Section updated successfully.')
            return redirect('students:section_list')
    else:
        form = SectionForm(instance=section)
    
    context = {
        'form': form,
        'title': 'Update Section',
        'is_update': True
    }
    return render(request, 'students/section_form.html', context)


@role_required(['admin'])
def section_delete(request, pk):
    """Delete an existing section"""
    section = get_object_or_404(Section, pk=pk)
    section.delete()
    messages.success(request, 'Section deleted successfully.')
    return redirect('students:section_list')

# ==========================================
# ACADEMIC YEAR MANAGEMENT
# ==========================================
from .forms import AcademicYearForm, SubjectForm

@role_required(['admin'])
def academic_year_list(request):
    """List all academic years"""
    academic_years = AcademicYear.objects.all().order_by('-start_date')
    context = {'academic_years': academic_years}
    return render(request, 'students/academic_year_list.html', context)


@role_required(['admin'])
def academic_year_create(request):
    """Create a new academic year"""
    if request.method == 'POST':
        form = AcademicYearForm(request.POST)
        if form.is_valid():
            year = form.save()
            # If this is set as active, deactivate others
            if year.is_active:
                AcademicYear.objects.exclude(id=year.id).update(is_active=False)
            messages.success(request, 'Academic Year created successfully.')
            return redirect('students:academic_year_list')
    else:
        form = AcademicYearForm()
    
    context = {
        'form': form,
        'title': 'Create Academic Year',
        'is_update': False
    }
    return render(request, 'students/academic_year_form.html', context)


@role_required(['admin'])
def academic_year_update(request, pk):
    """Update an existing academic year"""
    year = get_object_or_404(AcademicYear, pk=pk)
    if request.method == 'POST':
        form = AcademicYearForm(request.POST, instance=year)
        if form.is_valid():
            updated_year = form.save()
            # If this is set as active, deactivate others
            if updated_year.is_active:
                AcademicYear.objects.exclude(id=updated_year.id).update(is_active=False)
            messages.success(request, 'Academic Year updated successfully.')
            return redirect('students:academic_year_list')
    else:
        form = AcademicYearForm(instance=year)
    
    context = {
        'form': form,
        'title': 'Update Academic Year',
        'is_update': True
    }
    return render(request, 'students/academic_year_form.html', context)


# ==========================================
# SUBJECT MANAGEMENT
# ==========================================
# SUBJECT MANAGEMENT
# ==========================================

@role_required(['admin'])
def subject_list(request):
    """List all subjects organized by class, division, and subject type with rich sorting & filtering"""
    grades = Grade.objects.all().order_by('order', 'name')
    divisions = Division.objects.select_related('grade').all().order_by('grade__order', 'name')
    
    # Query parameters
    selected_grade_id = request.GET.get('grade')
    selected_division_id = request.GET.get('division')
    selected_subject_type = request.GET.get('subject_type')
    search_query = request.GET.get('search', '').strip()
    sort_by = request.GET.get('sort', 'default')
    
    # Base queryset with select_related
    subjects_qs = Subject.objects.select_related('grade', 'division', 'section').all()
    
    if selected_grade_id:
        subjects_qs = subjects_qs.filter(grade_id=selected_grade_id)
    if selected_division_id:
        subjects_qs = subjects_qs.filter(division_id=selected_division_id)
    if selected_subject_type:
        subjects_qs = subjects_qs.filter(subject_type=selected_subject_type)
    if search_query:
        subjects_qs = subjects_qs.filter(
            Q(name__icontains=search_query) | 
            Q(code__icontains=search_query) |
            Q(description__icontains=search_query)
        )
        
    # Sorting
    if sort_by == 'name_asc':
        subjects_qs = subjects_qs.order_by('name')
    elif sort_by == 'name_desc':
        subjects_qs = subjects_qs.order_by('-name')
    elif sort_by == 'code':
        subjects_qs = subjects_qs.order_by('code', 'name')
    elif sort_by == 'max_marks':
        subjects_qs = subjects_qs.order_by('-max_marks', 'name')
    else:
        subjects_qs = subjects_qs.order_by('grade__order', 'grade__name', 'subject_type', 'division__name', 'name')
        
    all_subjects = list(subjects_qs)
    total_subjects_count = len(all_subjects)
    
    # Build structured Grade groups for class-wise organized layout
    grade_subjects_map = {}
    ungrouped_subjects = []
    
    for subj in all_subjects:
        if subj.grade_id:
            grade_subjects_map.setdefault(subj.grade_id, []).append(subj)
        else:
            ungrouped_subjects.append(subj)
            
    grade_groups = []
    for grade in grades:
        subjs_for_grade = grade_subjects_map.get(grade.id, [])
        if not subjs_for_grade and (selected_grade_id or selected_division_id or selected_subject_type or search_query):
            continue
            
        hadiya_subjs = [s for s in subjs_for_grade if s.subject_type == 'hadiya']
        
        # Group division-specific subjects by division
        division_map = {}
        no_div_subjs = []
        for s in subjs_for_grade:
            if s.subject_type == 'division':
                if s.division:
                    division_map.setdefault(s.division, []).append(s)
                else:
                    no_div_subjs.append(s)
                    
        div_groups = []
        for div, div_subjs in division_map.items():
            div_groups.append({
                'division': div,
                'subjects': div_subjs,
                'count': len(div_subjs)
            })
            
        grade_groups.append({
            'grade': grade,
            'subjects': subjs_for_grade,
            'total_count': len(subjs_for_grade),
            'hadiya_subjects': hadiya_subjs,
            'hadiya_count': len(hadiya_subjs),
            'division_groups': div_groups,
            'no_div_subjects': no_div_subjs,
        })
        
    context = {
        'subjects': all_subjects,
        'grades': grades,
        'divisions': divisions,
        'grade_groups': grade_groups,
        'ungrouped_subjects': ungrouped_subjects,
        'total_subjects_count': total_subjects_count,
        'selected_grade_id': int(selected_grade_id) if selected_grade_id and str(selected_grade_id).isdigit() else None,
        'selected_division_id': int(selected_division_id) if selected_division_id and str(selected_division_id).isdigit() else None,
        'selected_subject_type': selected_subject_type,
        'search_query': search_query,
        'sort_by': sort_by,
    }
    return render(request, 'students/subject_list.html', context)


@role_required(['admin'])
def subject_create(request):
    """Create a new subject with optional prefilled grade/division"""
    initial_data = {}
    if request.GET.get('grade'):
        initial_data['grade'] = request.GET.get('grade')
    if request.GET.get('division'):
        initial_data['division'] = request.GET.get('division')
    if request.GET.get('subject_type'):
        initial_data['subject_type'] = request.GET.get('subject_type')
        
    if request.method == 'POST':
        form = SubjectForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Subject created successfully.')
            return redirect('students:subject_list')
    else:
        form = SubjectForm(initial=initial_data)
        
    context = {
        'form': form,
        'title': 'Create Subject',
        'is_update': False
    }
    return render(request, 'students/subject_form.html', context)


@role_required(['admin'])
def subject_update(request, pk):
    """Update an existing subject"""
    subject = get_object_or_404(Subject, pk=pk)
    if request.method == 'POST':
        form = SubjectForm(request.POST, instance=subject)
        if form.is_valid():
            form.save()
            messages.success(request, 'Subject updated successfully.')
            return redirect('students:subject_list')
    else:
        form = SubjectForm(instance=subject)
        
    context = {
        'form': form,
        'title': 'Update Subject',
        'is_update': True
    }
    return render(request, 'students/subject_form.html', context)


@role_required(['admin'])
def subject_delete(request, pk):
    """Delete an existing subject"""
    subject = get_object_or_404(Subject, pk=pk)
    if request.method == 'POST':
        name = subject.name
        subject.delete()
        messages.success(request, f'Subject "{name}" deleted successfully.')
        return redirect('students:subject_list')
    return render(request, 'students/subject_confirm_delete.html', {'subject': subject})


# --- Enquiry Views ---

def enquiry_create_view(request):
    """Public or admin view to submit a new enquiry"""
    from .forms import EnquiryForm
    from .models import Division, AcademicYear, GlobalSettings
    import json
    
    global_settings = GlobalSettings.load()
    admission_year = global_settings.admission_academic_year or AcademicYear.objects.filter(is_active=True).first()

    # If admissions are closed
    if not global_settings.is_admission_open:
        return render(request, 'students/enquiry_closed.html', {
            'admission_year': admission_year,
            'global_settings': global_settings
        })
    
    if request.method == 'POST':
        form = EnquiryForm(request.POST)
        if form.is_valid():
            enquiry = form.save(commit=False)
            
            # Explicitly bind to the current admission academic year
            if admission_year:
                enquiry.academic_year = admission_year
            else:
                active_year = AcademicYear.objects.filter(is_active=True).first()
                if active_year:
                    enquiry.academic_year = active_year
                
            enquiry.save()
            return redirect('students:enquiry_success', application_number=enquiry.application_number)
    else:
        form = EnquiryForm()

    # Pass division mapping for the dependent course dropdown
    divisions = list(Division.objects.values('id', 'name', 'section_id'))
    divisions_json = json.dumps(divisions)
        
    return render(request, 'students/enquiry_form.html', {
        'form': form,
        'divisions_json': divisions_json,
        'admission_year': admission_year,
        'global_settings': global_settings
    })

def enquiry_success_view(request, application_number):
    """Public page shown after successfully submitting an enquiry"""
    from .models import Enquiry
    enquiry = get_object_or_404(Enquiry, application_number=application_number)
    return render(request, 'students/enquiry_success.html', {
        'application_number': application_number,
        'enquiry': enquiry
    })

def enquiry_status_view(request):
    """Public page to check enquiry status using application number"""
    from .models import Enquiry
    enquiry = None
    searched = False
    
    # Check for both form submission (POST) or direct link (GET parameter)
    app_number = None
    if request.method == 'POST':
        app_number = request.POST.get('application_number', '').strip()
    else:
        app_number = request.GET.get('app_no', '').strip()
        
    if app_number:
        searched = True
        enquiry = Enquiry.objects.filter(application_number__iexact=app_number).first()
        if not enquiry:
            messages.error(request, 'Application not found. Please check your application number.')
            
    from .models import GlobalSettings
    global_settings = GlobalSettings.load()
            
    return render(request, 'students/enquiry_status.html', {
        'enquiry': enquiry,
        'searched': searched,
        'global_settings': global_settings
    })


def enquiry_list_view(request):
    """Dashboard to list enquiries segmented by academic year"""
    from .models import Enquiry, GlobalSettings, AcademicYear
    import urllib.parse
    
    global_settings = GlobalSettings.load()
    template = global_settings.whatsapp_message_template

    # Fetch all academic years that have enquiries, plus any active/admission years
    all_years = list(AcademicYear.objects.all().order_by('-start_date', '-name'))
    
    # Determine default selected year: from GET param or global admission year or active year
    selected_year_id = request.GET.get('academic_year')
    current_adm_year = global_settings.admission_academic_year or AcademicYear.objects.filter(is_active=True).first()

    selected_year = None
    if selected_year_id:
        if selected_year_id == 'all':
            selected_year = 'all'
        else:
            try:
                selected_year = AcademicYear.objects.filter(id=int(selected_year_id)).first()
            except (ValueError, TypeError):
                selected_year = current_adm_year
    else:
        selected_year = current_adm_year or (all_years[0] if all_years else None)

    # Base query filtered by selected academic year
    enquiries_qs = Enquiry.objects.all().select_related('course', 'section', 'academic_year').order_by('-created_at')
    if selected_year and selected_year != 'all':
        enquiries_qs = enquiries_qs.filter(academic_year=selected_year)

    all_enquiries = list(enquiries_qs)
    
    # Pre-compute WhatsApp URLs per enquiry to keep templates clean
    for enquiry in all_enquiries:
        status_url = request.build_absolute_uri(f"/students/enquiries/status/?app_no={enquiry.application_number}")
        message = template.format(
            name=enquiry.name,
            app_no=enquiry.application_number,
            status_link=status_url
        )
        enquiry.whatsapp_url = f"https://wa.me/{urllib.parse.urlencode({'phone': enquiry.phone})[6:]}?text={urllib.parse.quote(message)}"

    # Check if current view is an archive (past year)
    is_archive = False
    if selected_year and selected_year != 'all':
        if current_adm_year and selected_year.id != current_adm_year.id:
            is_archive = True

    # Separate querysets for tabs
    pending_enquiries = [e for e in all_enquiries if e.status == 'Pending']
    received_enquiries = [e for e in all_enquiries if e.status == 'Received']
    token_enquiries = [e for e in all_enquiries if e.status == 'Token Generated']
    enrolled_enquiries = [e for e in all_enquiries if e.status == 'Enrolled']

    # Total counts per academic year for badge counters
    year_stats = []
    for y in all_years:
        count = Enquiry.objects.filter(academic_year=y).count()
        is_cur = (current_adm_year and y.id == current_adm_year.id)
        year_stats.append({
            'year': y,
            'count': count,
            'is_current': is_cur
        })

    return render(request, 'students/enquiry_list.html', {
        'pending_enquiries': pending_enquiries,
        'received_enquiries': received_enquiries,
        'token_enquiries': token_enquiries,
        'enrolled_enquiries': enrolled_enquiries,
        'global_settings': global_settings,
        'all_years': all_years,
        'year_stats': year_stats,
        'selected_year': selected_year,
        'current_adm_year': current_adm_year,
        'is_archive': is_archive,
        'total_count': len(all_enquiries)
    })


@role_required(['admin'])
@require_POST
def enquiry_toggle_admission_view(request):
    """Toggle admission form open/closed status"""
    from .models import GlobalSettings
    settings = GlobalSettings.load()
    settings.is_admission_open = not settings.is_admission_open
    settings.save()
    status_str = "OPEN (Accepting Applications)" if settings.is_admission_open else "CLOSED (Applications Suspended)"
    messages.success(request, f"Admission Form status updated to: {status_str}")
    return redirect('students:enquiry_list')


@role_required(['admin'])
@require_POST
def enquiry_set_admission_year_view(request):
    """Set the active academic year for admissions"""
    from .models import GlobalSettings, AcademicYear
    year_id = request.POST.get('admission_year_id')
    settings = GlobalSettings.load()
    if year_id:
        ay = AcademicYear.objects.filter(id=year_id).first()
        if ay:
            settings.admission_academic_year = ay
            settings.save()
            messages.success(request, f"Active Admission Academic Year updated to: {ay.name}")
    return redirect('students:enquiry_list')


@role_required(['admin', 'teacher', 'ntstaff'])
def enquiry_print_list_view(request):
    """Renders a clean, print-friendly list of enquiries for the selected year"""
    from .models import Enquiry, AcademicYear
    selected_year_id = request.GET.get('academic_year')
    enquiries = Enquiry.objects.all().select_related('course', 'section', 'academic_year').order_by('-created_at')
    
    selected_year_name = "All Records"
    if selected_year_id and selected_year_id != 'all':
        try:
            ay = AcademicYear.objects.filter(id=int(selected_year_id)).first()
            if ay:
                enquiries = enquiries.filter(academic_year=ay)
                selected_year_name = ay.name
        except (ValueError, TypeError):
            pass

    return render(request, 'students/enquiry_print_list.html', {
        'enquiries': enquiries,
        'today': timezone.now(),
        'selected_year_name': selected_year_name
    })

def enquiry_generate_token_view(request, pk):
    """Generates the next sequential token for the day for the specific enquiry"""
    from .models import Enquiry
    from django.db.models import Max
    
    enquiry = get_object_or_404(Enquiry, pk=pk)
    
    if request.method == 'POST':
        if enquiry.status == 'Pending' or enquiry.status == 'Received':
            # Generate Token Logic
            today = timezone.now().date()
            # Find max token for today
            max_token = Enquiry.objects.filter(
                updated_at__date=today, 
                status='Token Generated'
            ).aggregate(Max('token_number'))['token_number__max']
            
            next_token = (max_token or 0) + 1
            
            enquiry.token_number = next_token
            enquiry.status = 'Token Generated'
            enquiry.save()
            messages.success(request, f'Token #{next_token} generated for {enquiry.name}.')
    
    return redirect('students:enquiry_list')

@role_required(['admin', 'teacher', 'ntstaff'])
def enquiry_mark_received(request, pk):
    """Marks a pending enquiry as Received"""
    from .models import Enquiry
    enquiry = get_object_or_404(Enquiry, pk=pk)
    
    if request.method == 'POST' and enquiry.status == 'Pending':
        enquiry.status = 'Received'
        enquiry.save()
        messages.success(request, f'Application {enquiry.application_number} marked as Received.')
        
    return redirect('students:enquiry_list')

@role_required(['admin', 'teacher', 'ntstaff'])
def enquiry_set_global_interview_date(request):
    """Sets the global, common interview date for all enquiries"""
    from .models import GlobalSettings
    
    if request.method == 'POST':
        form_type = request.POST.get('form_type')
        
        try:
            settings = GlobalSettings.load()
            
            if form_type == 'date_form':
                date_str = request.POST.get('global_interview_date')
                settings.common_interview_date = date_str if date_str else None
                settings.save()
                messages.success(request, f'Global interview date updated successfully.')
                
            elif form_type == 'whatsapp_form':
                msg_template = request.POST.get('whatsapp_message_template')
                if msg_template:
                    settings.whatsapp_message_template = msg_template
                    settings.save()
                    messages.success(request, f'WhatsApp message template updated successfully.')
                    
        except Exception as e:
            messages.error(request, f'Failed to update settings. Error: {e}')
                
    return redirect('students:enquiry_list')

def enquiry_token_print_view(request, pk):
    """View to print a generated token"""
    from .models import Enquiry
    enquiry = get_object_or_404(Enquiry, pk=pk)
    return render(request, 'students/enquiry_token_print.html', {'enquiry': enquiry})


def enquiry_enroll_view(request, pk):
    """One-click transition from Enquiry to Student profile"""
    from .models import Enquiry, Student
    
    enquiry = get_object_or_404(Enquiry, pk=pk)
    
    if enquiry.status == 'Enrolled':
        messages.info(request, 'This enquiry is already enrolled.')
        return redirect('students:enquiry_list')

    if request.method == 'POST':
        # Create a new student profile and pre-fill fields
        # Using a temporary unique ID generation for the newly enrolled student
        import random
        temp_id = f"TEMP-{random.randint(1000, 9999)}"
        
        # We assume the name has first and last components, or store everything in first_name
        name_parts = enquiry.name.split(' ', 1)
        first_name = name_parts[0]
        last_name = name_parts[1] if len(name_parts) > 1 else ''
        
        # Create student profile
        new_student = Student.objects.create(
            student_id=temp_id,
            first_name=first_name,
            last_name=last_name,
            phone=enquiry.phone,
            address=enquiry.district
        )
        
        # Update Enquiry status
        enquiry.status = 'Enrolled'
        enquiry.save()
        
        # Check if academic year is available from enquiry, otherwise fallback
        from .models import AcademicYear, Enrollment
        year = enquiry.academic_year
        if not year:
            year = AcademicYear.objects.filter(is_active=True).first()

        if year:
            Enrollment.objects.create(
                student=new_student,
                academic_year=year,
                section=enquiry.section,
                division=enquiry.course,
                grade=None  # Admin must set proper Grade on edit page
            )

        messages.success(request, f'Enquiry {enquiry.name} enrolled successfully! Please assign their proper Student ID and Academic Enrollment below.')
        # Redirect to the student edit form to complete other fields
        return redirect('students:student_edit', pk=new_student.pk)
        
    return redirect('students:enquiry_list')

@role_required(['admin', 'teacher', 'ntstaff'])
def enquiry_update_view(request, pk):
    """View to edit an existing enquiry"""
    from .models import Enquiry, Division
    from .forms import EnquiryForm
    import json
    
    enquiry = get_object_or_404(Enquiry, pk=pk)
    
    if request.method == 'POST':
        form = EnquiryForm(request.POST, instance=enquiry)
        if form.is_valid():
            form.save()
            messages.success(request, f'Enquiry for {enquiry.name} updated successfully.')
            return redirect('students:enquiry_list')
    else:
        form = EnquiryForm(instance=enquiry)

    # Pass division mapping for the dependent course dropdown
    divisions = list(Division.objects.values('id', 'name', 'section_id'))
    divisions_json = json.dumps(divisions)
        
    return render(request, 'students/enquiry_edit.html', {
        'form': form,
        'enquiry': enquiry,
        'divisions_json': divisions_json
    })

@role_required(['admin', 'teacher', 'ntstaff'])
def enquiry_delete_view(request, pk):
    """View to delete an enquiry"""
    from .models import Enquiry
    enquiry = get_object_or_404(Enquiry, pk=pk)
    
    if request.method == 'POST':
        name = enquiry.name
        enquiry.delete()
        messages.success(request, f'Enquiry for {name} deleted successfully.')
        return redirect('students:enquiry_list')
        
    return render(request, 'students/enquiry_confirm_delete.html', {'enquiry': enquiry})


# --- GRADE CRUD ---

@role_required(['admin'])
def grade_list(request):
    grades = Grade.objects.all()
    return render(request, 'students/grade_list.html', {'grades': grades})

@role_required(['admin'])
def grade_create(request):
    if request.method == 'POST':
        form = GradeForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Grade created successfully.')
            return redirect('students:grade_list')
    else:
        form = GradeForm()
    return render(request, 'students/grade_form.html', {'form': form})

@role_required(['admin'])
def grade_update(request, pk):
    grade = get_object_or_404(Grade, pk=pk)
    if request.method == 'POST':
        form = GradeForm(request.POST, instance=grade)
        if form.is_valid():
            form.save()
            messages.success(request, 'Grade updated successfully.')
            return redirect('students:grade_list')
    else:
        form = GradeForm(instance=grade)
    return render(request, 'students/grade_form.html', {'form': form, 'is_update': True})

@role_required(['admin'])
def grade_delete(request, pk):
    grade = get_object_or_404(Grade, pk=pk)
    if request.method == 'POST':
        grade.delete()
        messages.success(request, 'Grade deleted successfully.')
        return redirect('students:grade_list')
    return render(request, 'students/grade_confirm_delete.html', {'grade': grade})

# --- DIVISION CRUD ---

@role_required(['admin'])
def division_list(request):
    grades = Grade.objects.prefetch_related('divisions', 'section').all().order_by('order', 'name')
    unassigned_divisions = Division.objects.filter(grade__isnull=True)
    divisions = Division.objects.select_related('grade', 'section').all()
    return render(request, 'students/division_list.html', {
        'grades': grades,
        'divisions': divisions,
        'unassigned_divisions': unassigned_divisions,
    })

@role_required(['admin'])
def division_create(request):
    initial = {}
    if request.GET.get('grade'):
        initial['grade'] = request.GET.get('grade')
    if request.method == 'POST':
        form = DivisionForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Division created successfully.')
            return redirect('students:division_list')
    else:
        form = DivisionForm(initial=initial)
    return render(request, 'students/division_form.html', {'form': form})

@role_required(['admin'])
def division_update(request, pk):
    division = get_object_or_404(Division, pk=pk)
    if request.method == 'POST':
        form = DivisionForm(request.POST, instance=division)
        if form.is_valid():
            form.save()
            messages.success(request, 'Division updated successfully.')
            return redirect('students:division_list')
    else:
        form = DivisionForm(instance=division)
    return render(request, 'students/division_form.html', {'form': form, 'is_update': True})

@role_required(['admin'])
def division_delete(request, pk):
    division = get_object_or_404(Division, pk=pk)
    if request.method == 'POST':
        division.delete()
        messages.success(request, 'Division deleted successfully.')
        return redirect('students:division_list')
    return render(request, 'students/division_confirm_delete.html', {'division': division})

def api_get_divisions_by_grade(request):
    """Returns JSON list of divisions filtered by grade_id for dynamic form dropdowns."""
    grade_id = request.GET.get('grade_id')
    if grade_id:
        divisions = Division.objects.filter(grade_id=grade_id).order_by('name')
    else:
        divisions = Division.objects.all().order_by('grade__name', 'name')
    
    data = [{'id': d.id, 'name': d.name, 'full_name': str(d)} for d in divisions]
    return JsonResponse({'divisions': data})



from django.contrib.auth.models import User
from .forms import UserManageForm
from .models import UserProfile

@role_required(['admin'])
def user_list(request):
    users = User.objects.select_related('profile').all().order_by('-date_joined')
    return render(request, 'students/user_list.html', {'users': users})

@role_required(['admin'])
def user_create(request):
    if request.method == 'POST':
        form = UserManageForm(request.POST)
        if form.is_valid():
            user = form.save(commit=False)
            password = form.cleaned_data.get('password')
            if password:
                user.set_password(password)
            user.save()
            
            # The signal might create a default profile, so let's update it or create it
            profile, created = UserProfile.objects.get_or_create(user=user)
            profile.role = form.cleaned_data.get('role')
            profile.student_record = form.cleaned_data.get('student_record')
            profile.save()
            
            messages.success(request, f'User {user.username} created successfully.')
            return redirect('students:user_list')
    else:
        form = UserManageForm()
    
    return render(request, 'students/user_form.html', {'form': form, 'title': 'Create User'})

@role_required(['admin'])
def user_update(request, pk):
    user = get_object_or_404(User, pk=pk)
    profile = getattr(user, 'profile', None)
    
    if request.method == 'POST':
        form = UserManageForm(request.POST, instance=user)
        if form.is_valid():
            updated_user = form.save(commit=False)
            password = form.cleaned_data.get('password')
            if password:
                updated_user.set_password(password)
            updated_user.save()
            
            if not profile:
                profile = UserProfile.objects.create(user=updated_user)
                
            profile.role = form.cleaned_data.get('role')
            profile.student_record = form.cleaned_data.get('student_record')
            profile.save()
            
            messages.success(request, f'User {updated_user.username} updated successfully.')
            return redirect('students:user_list')
    else:
        initial = {}
        if profile:
            initial['role'] = profile.role
            initial['student_record'] = profile.student_record
        form = UserManageForm(instance=user, initial=initial)
        
    return render(request, 'students/user_form.html', {'form': form, 'title': 'Edit User'})

@role_required(['admin'])
def user_delete(request, pk):
    user_obj = get_object_or_404(User, pk=pk)
    if user_obj.is_superuser and request.user.pk != user_obj.pk:
        messages.error(request, "You cannot delete other superusers.")
        return redirect('students:user_list')
        
    if request.method == 'POST':
        user_obj.delete()
        messages.success(request, 'User deleted successfully.')
        return redirect('students:user_list')
    return render(request, 'students/user_confirm_delete.html', {'user_obj': user_obj})

from .models import Alumni, AlumniRegistry
from .forms import AlumniTransferForm, AlumniForm, AlumniRegistryForm

@login_required
@role_required(['admin', 'teacher'])
def alumni_list(request):
    """List all registered alumni"""
    alumni_records = Alumni.objects.select_related('student').all()
    
    # Generic search
    search_query = request.GET.get('search', '')
    if search_query:
        alumni_records = alumni_records.filter(
            Q(student__first_name__icontains=search_query) |
            Q(student__last_name__icontains=search_query) |
            Q(student__student_id__icontains=search_query) |
            Q(graduation_year__icontains=search_query)
        )
        
    context = {
        'alumni_records': alumni_records,
        'search_query': search_query,
        'page_title': 'Alumni Registry'
    }
    return render(request, 'students/alumni_list.html', context)

@login_required
@role_required(['admin'])
def transfer_to_alumni(request, student_id):
    """Transfer an active student to alumni status"""
    student = get_object_or_404(Student, id=student_id)
    
    # Check if already alumni
    if hasattr(student, 'alumni_record'):
        messages.warning(request, f"{student.full_name} is already registered as an Alumni.")
        return redirect('students:alumni_list')
        
    if request.method == 'POST':
        form = AlumniTransferForm(request.POST)
        if form.is_valid():
            alumni = form.save(commit=False)
            alumni.student = student
            alumni.save()
            
            # Deactivate student immediately upon transfer
            student.is_active = False
            student.save()
            
            messages.success(request, f"Successfully transferred {student.full_name} to the Alumni Registry.")
            return redirect('students:alumni_list')
    else:
        # Default graduation year to current year
        import datetime
        form = AlumniTransferForm(initial={'graduation_year': str(datetime.date.today().year)})
        
    context = {
        'form': form,
        'student': student,
        'page_title': f'Transfer {student.full_name} to Alumni'
    }
    return render(request, 'students/alumni_form.html', context)

@login_required
@role_required(['admin'])
def alumni_update(request, pk):
    alumni = get_object_or_404(Alumni, pk=pk)
    
    if request.method == 'POST':
        form = AlumniForm(request.POST, instance=alumni)
        if form.is_valid():
            form.save()
            messages.success(request, f"Alumni record for {alumni.student.full_name} updated successfully.")
            return redirect('students:alumni_list')
    else:
        form = AlumniForm(instance=alumni)
        
    context = {
        'form': form,
        'alumni': alumni,
        'is_update': True,
        'page_title': f'Update Alumni: {alumni.student.full_name}'
    }
    return render(request, 'students/alumni_form.html', context)

@login_required
@role_required(['admin'])
def alumni_delete(request, pk):
    alumni = get_object_or_404(Alumni, pk=pk)
    if request.method == 'POST':
        student = alumni.student
        reactivate = request.POST.get('reactivate') == 'on'
        
        alumni.delete()
        
        if reactivate:
            student.is_active = True
            student.save()
            messages.success(request, f"Alumni record deleted and {student.full_name} has been restored to active student status.")
        else:
            messages.success(request, f"Alumni record for {student.full_name} deleted successfully.")
            
        return redirect('students:alumni_list')
        
    return render(request, 'students/alumni_confirm_delete.html', {'alumni': alumni})

from .models import Enrollment, AcademicYear, Grade

@login_required
@role_required(['admin'])
def alumni_bulk_transfer(request):
    """Bulk transfer an entire class to alumni registry"""
    active_year = AcademicYear.objects.filter(is_active=True).first()
    grades = Grade.objects.all().order_by('name')
    
    if request.method == 'POST':
        grade_id = request.POST.get('grade')
        graduation_year = request.POST.get('graduation_year')
        remarks = request.POST.get('remarks', f'Bulk transferred at end of {active_year.name if active_year else "term"}')
        
        if grade_id and graduation_year:
            # Get all active students enrolled in this grade
            enrollments = Enrollment.objects.filter(
                academic_year=active_year, 
                grade_id=grade_id,
                student__is_active=True
            ).select_related('student')
            
            transferred_count = 0
            for enrollment in enrollments:
                student = enrollment.student
                # Avoid duplicates
                if not hasattr(student, 'alumni_record'):
                    Alumni.objects.create(
                        student=student,
                        graduation_year=graduation_year,
                        remarks=remarks,
                        current_status='Graduated (Bulk Transfer)'
                    )
                    student.is_active = False
                    student.save()
                    transferred_count += 1
            
            if transferred_count > 0:
                messages.success(request, f"Successfully created alumni records for {transferred_count} students.")
            else:
                messages.warning(request, "No active students found in that class without an existing alumni record.")
                
            return redirect('students:alumni_list')
        else:
            messages.error(request, "Grade and Graduation Year are required for bulk transfer.")
            
    import datetime
    current_year = str(datetime.date.today().year)
    
    context = {
        'page_title': 'Bulk Transfer Class to Alumni',
        'grades': grades,
        'current_year': current_year,
        'active_year': active_year
    }
    return render(request, 'students/alumni_bulk_transfer.html', context)


@login_required
@role_required(['admin'])
def alumni_bulk_restore(request):
    """Bulk restore/revert an entire class from alumni registry back to active roster"""
    active_year = AcademicYear.objects.filter(is_active=True).first()
    grades = Grade.objects.all().order_by('name')
    
    if request.method == 'POST':
        grade_id = request.POST.get('grade')
        graduation_year = request.POST.get('graduation_year')
        
        if grade_id and graduation_year:
            # Find alumni matching this grade in the active year and the provided graduation year
            alumni_records = Alumni.objects.filter(
                graduation_year=graduation_year,
                student__enrollments__academic_year=active_year,
                student__enrollments__grade_id=grade_id
            ).distinct()
            
            restored_count = 0
            for alumni in alumni_records:
                student = alumni.student
                alumni.delete()
                student.is_active = True
                student.save()
                restored_count += 1
            
            if restored_count > 0:
                messages.success(request, f"Successfully restored {restored_count} students back to active rosters.")
            else:
                messages.warning(request, "No matching alumni records found to restore.")
                
            return redirect('students:alumni_list')
        else:
            messages.error(request, "Grade and Graduation Year are required for bulk restore.")
            
    import datetime
    current_year = str(datetime.date.today().year)
    
    context = {
        'page_title': 'Bulk Restore Class from Alumni',
        'grades': grades,
        'current_year': current_year,
        'active_year': active_year
    }
    return render(request, 'students/alumni_bulk_restore.html', context)


# ==========================================================
# COLLECTED ALUMNI REGISTRY (EXCEL BULK UPLOAD & DIRECTORY)
# ==========================================================

@login_required
@role_required(['admin', 'teacher', 'accountant'])
def alumni_registry_list(request):
    """
    Display the list of collected alumni saved in Excel with search, filters,
    pagination, and quick upload modal.
    """
    from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger

    query = request.GET.get('search', '').strip()
    course_filter = request.GET.get('course', '').strip()
    year_filter = request.GET.get('admission_year', '').strip()

    records = AlumniRegistry.objects.all()

    if query:
        records = records.filter(
            Q(name__icontains=query) |
            Q(alumni_id__icontains=query) |
            Q(phone_number__icontains=query) |
            Q(course__icontains=query) |
            Q(admission_year__icontains=query) |
            Q(sl_no__icontains=query)
        )

    if course_filter:
        records = records.filter(course=course_filter)

    if year_filter:
        records = records.filter(admission_year=year_filter)

    from django.db.models.functions import Cast
    from django.db.models import IntegerField, Case, When, Value

    # Annotate numeric value for alumni_id
    records = records.annotate(
        has_no_id=Case(
            When(alumni_id__isnull=True, then=Value(1)),
            When(alumni_id='', then=Value(1)),
            default=Value(0),
            output_field=IntegerField()
        ),
        alumni_id_num=Cast('alumni_id', output_field=IntegerField())
    )

    # Sorting options (default: by numeric alumni id ascending)
    sort_by = request.GET.get('sort', 'alumni_id').strip()
    sort_mapping = {
        'alumni_id': ['has_no_id', 'alumni_id_num', 'alumni_id', 'name'],
        'alumni_id_asc': ['has_no_id', 'alumni_id_num', 'alumni_id', 'name'],
        'alumni_id_desc': ['has_no_id', '-alumni_id_num', '-alumni_id', 'name'],
        'course': ['course', 'has_no_id', 'alumni_id_num', 'name'],
        'course_desc': ['-course', 'has_no_id', 'alumni_id_num', 'name'],
        'admission_year': ['-admission_year', 'has_no_id', 'alumni_id_num', 'name'],
        'year': ['-admission_year', 'has_no_id', 'alumni_id_num', 'name'],
        'year_desc': ['-admission_year', 'has_no_id', 'alumni_id_num', 'name'],
        'year_asc': ['admission_year', 'has_no_id', 'alumni_id_num', 'name'],
        'name': ['name', 'has_no_id', 'alumni_id_num'],
        'name_desc': ['-name', 'has_no_id', 'alumni_id_num'],
    }
    order_fields = sort_mapping.get(sort_by, ['has_no_id', 'alumni_id_num', 'alumni_id', 'name'])
    records = records.order_by(*order_fields)

    # Summary statistics
    total_count = AlumniRegistry.objects.count()
    filtered_count = records.count()
    unique_courses = AlumniRegistry.objects.exclude(course__isnull=True).exclude(course='').values_list('course', flat=True).distinct().order_by('course')
    unique_years = AlumniRegistry.objects.exclude(admission_year__isnull=True).exclude(admission_year='').values_list('admission_year', flat=True).distinct().order_by('-admission_year')
    with_phone_count = AlumniRegistry.objects.exclude(phone_number__isnull=True).exclude(phone_number='').count()

    # Pagination
    page = request.GET.get('page', 1)
    paginator = Paginator(records, 50)
    try:
        page_obj = paginator.page(page)
    except PageNotAnInteger:
        page_obj = paginator.page(1)
    except EmptyPage:
        page_obj = paginator.page(paginator.num_pages)

    form = AlumniRegistryForm()

    context = {
        'page_title': 'Alumni Registry',
        'records': page_obj,
        'page_obj': page_obj,
        'paginator': paginator,
        'total_count': total_count,
        'filtered_count': filtered_count,
        'unique_courses': unique_courses,
        'unique_years': unique_years,
        'with_phone_count': with_phone_count,
        'search_query': query,
        'selected_course': course_filter,
        'selected_year': year_filter,
        'current_sort': sort_by,
        'form': form,
    }
    return render(request, 'students/alumni_registry_list.html', context)


@login_required
@role_required(['admin', 'teacher', 'accountant'])
def alumni_registry_upload(request):
    """
    Bulk upload collected alumni from Excel / CSV file matching headers:
    ALUMNI ID, Sl No, Name of Student, Phone Number, Course, Admission Year
    """
    if request.method != 'POST':
        return redirect('students:alumni_registry_list')

    if 'excel_file' not in request.FILES:
        messages.error(request, 'Please select an Excel or CSV file to upload.')
        return redirect('students:alumni_registry_list')

    excel_file = request.FILES['excel_file']
    filename = excel_file.name.lower()

    if not (filename.endswith('.xlsx') or filename.endswith('.xls') or filename.endswith('.csv')):
        messages.error(request, 'Invalid file format. Please upload an Excel (.xlsx, .xls) or CSV file.')
        return redirect('students:alumni_registry_list')

    if not PANDAS_AVAILABLE:
        messages.error(request, 'pandas library is required for bulk import. Please install it: pip install pandas openpyxl')
        return redirect('students:alumni_registry_list')

    try:
        if filename.endswith('.csv'):
            df = pd.read_csv(excel_file)
        else:
            df = pd.read_excel(excel_file)

        if df.empty:
            messages.warning(request, 'The uploaded spreadsheet contains no data.')
            return redirect('students:alumni_registry_list')

        # Detect columns with flexible, case-insensitive matching
        col_map = {}
        for col in df.columns:
            clean_col = str(col).lower().strip().replace('_', ' ').replace('.', '')
            # Match Alumni ID
            if any(k in clean_col for k in ['alumni id', 'alumni no', 'alumniid']) or clean_col == 'id':
                col_map['alumni_id'] = col
            # Match Sl No
            elif any(k in clean_col for k in ['sl no', 'slno', 's no', 'sno', 'serial no', 'serial']):
                col_map['sl_no'] = col
            # Match Name of Student
            elif any(k in clean_col for k in ['name of student', 'student name', 'candidate name']) or clean_col in ['name', 'student']:
                col_map['name'] = col
            # Match Phone Number
            elif any(k in clean_col for k in ['phone number', 'phone', 'mobile number', 'mobile no', 'mobile', 'contact', 'whatsapp']):
                col_map['phone_number'] = col
            # Match Course
            elif any(k in clean_col for k in ['course', 'department', 'stream', 'programme', 'program', 'branch', 'class']):
                col_map['course'] = col
            # Match Admission Year
            elif any(k in clean_col for k in ['admission year', 'admission', 'joining year', 'academic year']) or clean_col in ['year', 'batch']:
                col_map['admission_year'] = col

        if 'name' not in col_map:
            messages.error(
                request,
                "Could not find the 'Name of Student' column in the uploaded file. Expected headers: ALUMNI ID, Sl No, Name of Student, Phone Number, Course, Admission Year."
            )
            return redirect('students:alumni_registry_list')

        created_count = 0
        updated_count = 0
        skipped_count = 0

        for index, row in df.iterrows():
            def get_val(key):
                if key not in col_map:
                    return ""
                val = row.get(col_map[key])
                if pd.isna(val) or val is None:
                    return ""
                if isinstance(val, float) and val.is_integer():
                    return str(int(val)).strip()
                val_str = str(val).strip()
                if val_str.endswith('.0') and val_str[:-2].isdigit():
                    val_str = val_str[:-2]
                return val_str

            student_name = get_val('name')
            if not student_name:
                skipped_count += 1
                continue

            alumni_id = get_val('alumni_id')
            sl_no = get_val('sl_no')
            phone_number = get_val('phone_number')
            course = get_val('course')
            admission_year = get_val('admission_year')

            # Search by alumni_id if provided
            record = None
            if alumni_id:
                record = AlumniRegistry.objects.filter(alumni_id=alumni_id).first()

            # Fallback search by exact name and admission year
            if not record and student_name:
                cand = AlumniRegistry.objects.filter(name__iexact=student_name)
                if admission_year:
                    cand = cand.filter(admission_year=admission_year)
                if course:
                    cand = cand.filter(course__iexact=course)
                record = cand.first()

            if record:
                if alumni_id:
                    record.alumni_id = alumni_id
                if sl_no:
                    record.sl_no = sl_no
                record.name = student_name
                if phone_number:
                    record.phone_number = phone_number
                if course:
                    record.course = course
                if admission_year:
                    record.admission_year = admission_year
                record.save()
                updated_count += 1
            else:
                if not alumni_id:
                    year_prefix = admission_year if (admission_year and len(admission_year) == 4 and admission_year.isdigit()) else "REG"
                    count = AlumniRegistry.objects.count() + 1
                    alumni_id = f"ALM-{year_prefix}-{count:04d}"

                AlumniRegistry.objects.create(
                    alumni_id=alumni_id,
                    sl_no=sl_no,
                    name=student_name,
                    phone_number=phone_number,
                    course=course,
                    admission_year=admission_year,
                )
                created_count += 1

        msg = f"Bulk upload completed: {created_count} alumni created, {updated_count} records updated."
        if skipped_count > 0:
            msg += f" ({skipped_count} empty rows skipped)"
        messages.success(request, msg)

    except Exception as e:
        messages.error(request, f"Error processing file: {str(e)}")

    return redirect('students:alumni_registry_list')


@login_required
@role_required(['admin', 'teacher', 'accountant'])
def alumni_registry_template(request):
    """Download standard Excel template with exact headers"""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Alumni Registry"

    headers = [
        ("ALUMNI ID", 18),
        ("Sl No", 10),
        ("Name of Student", 28),
        ("Phone Number", 18),
        ("Course", 26),
        ("Admission Year", 16),
    ]

    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    align_center = Alignment(horizontal="center", vertical="center")
    align_left = Alignment(horizontal="left", vertical="center")

    thin_border = Border(
        left=Side(style='thin', color='CBD5E1'),
        right=Side(style='thin', color='CBD5E1'),
        top=Side(style='thin', color='CBD5E1'),
        bottom=Side(style='thin', color='CBD5E1')
    )

    for col_idx, (col_name, col_width) in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=col_name)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = align_center if col_idx in [1, 2, 4, 6] else align_left
        cell.border = thin_border
        ws.column_dimensions[get_column_letter(col_idx)].width = col_width

    samples = [
        ("ALM-2022-001", "1", "Fathima Thasni N R", "9876543210", "B.Com Computer Application", "2022"),
        ("ALM-2022-002", "2", "Aysha Nihala K", "9876543211", "B.A. English", "2022"),
        ("ALM-2021-001", "3", "Hiba Maryam", "9876543212", "B.Sc Psychology", "2021"),
        ("ALM-2020-001", "4", "Sumayya Thasni", "9876543213", "B.Com Finance", "2020"),
    ]

    for row_idx, row_data in enumerate(samples, start=2):
        for col_idx, val in enumerate(row_data, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            cell.alignment = align_center if col_idx in [1, 2, 4, 6] else align_left
            cell.border = thin_border

    ws.row_dimensions[1].height = 26

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="Alumni_Registry_Template.xlsx"'
    wb.save(response)
    return response


@login_required
@role_required(['admin', 'teacher', 'accountant'])
def alumni_registry_export(request):
    """Export alumni registry records to Excel"""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Alumni Registry"

    records = AlumniRegistry.objects.all()

    search_query = request.GET.get('search', '').strip()
    course_filter = request.GET.get('course', '').strip()
    year_filter = request.GET.get('admission_year', '').strip()

    if search_query:
        records = records.filter(
            Q(name__icontains=search_query) |
            Q(alumni_id__icontains=search_query) |
            Q(phone_number__icontains=search_query) |
            Q(course__icontains=search_query) |
            Q(admission_year__icontains=search_query)
        )
    if course_filter:
        records = records.filter(course=course_filter)
    if year_filter:
        records = records.filter(admission_year=year_filter)

    from django.db.models.functions import Cast
    from django.db.models import IntegerField, Case, When, Value

    records = records.annotate(
        has_no_id=Case(
            When(alumni_id__isnull=True, then=Value(1)),
            When(alumni_id='', then=Value(1)),
            default=Value(0),
            output_field=IntegerField()
        ),
        alumni_id_num=Cast('alumni_id', output_field=IntegerField())
    )

    sort_by = request.GET.get('sort', 'alumni_id').strip()
    sort_mapping = {
        'alumni_id': ['has_no_id', 'alumni_id_num', 'alumni_id', 'name'],
        'alumni_id_asc': ['has_no_id', 'alumni_id_num', 'alumni_id', 'name'],
        'alumni_id_desc': ['has_no_id', '-alumni_id_num', '-alumni_id', 'name'],
        'course': ['course', 'has_no_id', 'alumni_id_num', 'name'],
        'course_desc': ['-course', 'has_no_id', 'alumni_id_num', 'name'],
        'admission_year': ['-admission_year', 'has_no_id', 'alumni_id_num', 'name'],
        'year': ['-admission_year', 'has_no_id', 'alumni_id_num', 'name'],
        'year_desc': ['-admission_year', 'has_no_id', 'alumni_id_num', 'name'],
        'year_asc': ['admission_year', 'has_no_id', 'alumni_id_num', 'name'],
        'name': ['name', 'has_no_id', 'alumni_id_num'],
        'name_desc': ['-name', 'has_no_id', 'alumni_id_num'],
    }
    order_fields = sort_mapping.get(sort_by, ['has_no_id', 'alumni_id_num', 'alumni_id', 'name'])
    records = records.order_by(*order_fields)

    headers = [
        ("ALUMNI ID", 18),
        ("Sl No", 10),
        ("Name of Student", 28),
        ("Phone Number", 18),
        ("Course", 26),
        ("Admission Year", 16),
        ("Remarks", 25)
    ]

    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    align_center = Alignment(horizontal="center", vertical="center")
    align_left = Alignment(horizontal="left", vertical="center")

    thin_border = Border(
        left=Side(style='thin', color='CBD5E1'),
        right=Side(style='thin', color='CBD5E1'),
        top=Side(style='thin', color='CBD5E1'),
        bottom=Side(style='thin', color='CBD5E1')
    )

    for col_idx, (col_name, col_width) in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=col_name)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = align_center if col_idx in [1, 2, 4, 6] else align_left
        cell.border = thin_border
        ws.column_dimensions[get_column_letter(col_idx)].width = col_width

    for row_idx, r in enumerate(records, start=2):
        row_values = [
            r.alumni_id or "",
            r.sl_no or "",
            r.name or "",
            r.phone_number or "",
            r.course or "",
            r.admission_year or "",
            r.remarks or ""
        ]
        for col_idx, val in enumerate(row_values, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            cell.alignment = align_center if col_idx in [1, 2, 4, 6] else align_left
            cell.border = thin_border

    ws.row_dimensions[1].height = 26

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="Alumni_Registry_Export.xlsx"'
    wb.save(response)
    return response


@login_required
@role_required(['admin', 'teacher', 'accountant'])
def alumni_registry_create(request):
    """Manually add an alumni registry record"""
    if request.method == 'POST':
        form = AlumniRegistryForm(request.POST)
        if form.is_valid():
            alumni = form.save(commit=False)
            if not alumni.alumni_id:
                year_prefix = alumni.admission_year if (alumni.admission_year and len(alumni.admission_year) == 4 and alumni.admission_year.isdigit()) else "REG"
                count = AlumniRegistry.objects.count() + 1
                alumni.alumni_id = f"ALM-{year_prefix}-{count:04d}"
            alumni.save()
            messages.success(request, f"Alumni record for {alumni.name} added successfully.")
            return redirect('students:alumni_registry_list')
        else:
            messages.error(request, "Please correct the errors in the form.")
    return redirect('students:alumni_registry_list')


@login_required
@role_required(['admin', 'teacher', 'accountant'])
def alumni_registry_update(request, pk):
    """Edit an alumni registry record"""
    alumni = get_object_or_404(AlumniRegistry, pk=pk)
    if request.method == 'POST':
        form = AlumniRegistryForm(request.POST, instance=alumni)
        if form.is_valid():
            form.save()
            messages.success(request, f"Alumni record for {alumni.name} updated successfully.")
            return redirect('students:alumni_registry_list')
    else:
        form = AlumniRegistryForm(instance=alumni)

    context = {
        'form': form,
        'alumni': alumni,
        'page_title': f"Edit Alumni: {alumni.name}",
    }
    return render(request, 'students/alumni_registry_form.html', context)


@login_required
@role_required(['admin'])
def alumni_registry_delete(request, pk):
    """Delete an alumni registry record"""
    alumni = get_object_or_404(AlumniRegistry, pk=pk)
    if request.method == 'POST':
        name = alumni.name
        alumni.delete()
        messages.success(request, f"Alumni record for {name} deleted successfully.")
    return redirect('students:alumni_registry_list')


@login_required
@role_required(['admin'])
def alumni_registry_bulk_delete(request):
    """Bulk delete selected alumni registry records"""
    if request.method == 'POST':
        selected_ids = request.POST.getlist('selected_ids')
        if selected_ids:
            deleted_count, _ = AlumniRegistry.objects.filter(id__in=selected_ids).delete()
            messages.success(request, f"Successfully deleted {deleted_count} alumni records.")
        else:
            messages.warning(request, "No alumni records selected for deletion.")
    return redirect('students:alumni_registry_list')



# --- Job Vacancy Views ---
from .models import JobOpening, JobApplication
from .forms import JobOpeningForm, JobApplicationForm

def career_page(request):
    """Public page listing job vacancies"""
    today = date.today()
    job_openings = JobOpening.objects.filter(is_active=True).filter(
        Q(validity__gte=today) | Q(validity__isnull=True)
    )
    return render(request, 'students/career.html', {'job_openings': job_openings})

def job_apply(request, job_id):
    """Public job application form"""
    job = get_object_or_404(JobOpening, id=job_id, is_active=True)
    if request.method == 'POST':
        form = JobApplicationForm(request.POST, request.FILES)
        if form.is_valid():
            application = form.save(commit=False)
            application.job = job
            application.save()
            return redirect('students:job_success', application_number=application.application_number)
    else:
        form = JobApplicationForm()
    
    return render(request, 'students/job_application_form.html', {'form': form, 'job': job})

def job_success(request, application_number):
    """Success page after job application"""
    application = get_object_or_404(JobApplication, application_number=application_number)
    return render(request, 'students/job_success.html', {'application': application})

@role_required(['admin'])
def job_vacancy_list_admin(request):
    """Admin view to manage job vacancies"""
    job_openings = JobOpening.objects.all()
    return render(request, 'students/admin/job_vacancy_list.html', {'job_openings': job_openings})

@role_required(['admin'])
def job_vacancy_create(request):
    """Admin view to create a job vacancy"""
    if request.method == 'POST':
        form = JobOpeningForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Job vacancy announced successfully.')
            return redirect('students:job_vacancy_list_admin')
    else:
        form = JobOpeningForm()
    return render(request, 'students/admin/job_opening_form.html', {'form': form, 'title': 'Announce New Job'})

@role_required(['admin'])
def job_vacancy_update(request, pk):
    """Admin view to update a job vacancy"""
    job = get_object_or_404(JobOpening, pk=pk)
    if request.method == 'POST':
        form = JobOpeningForm(request.POST, instance=job)
        if form.is_valid():
            form.save()
            messages.success(request, 'Job vacancy updated successfully.')
            return redirect('students:job_vacancy_list_admin')
    else:
        form = JobOpeningForm(instance=job)
    return render(request, 'students/admin/job_opening_form.html', {'form': form, 'title': 'Edit Job Vacancy'})

@role_required(['admin'])
def job_vacancy_delete(request, pk):
    """Admin view to delete a job vacancy"""
    job = get_object_or_404(JobOpening, pk=pk)
    if request.method == 'POST':
        job.delete()
        messages.success(request, 'Job vacancy deleted.')
        return redirect('students:job_vacancy_list_admin')
    return render(request, 'students/admin/job_opening_confirm_delete.html', {'job': job})

@role_required(['admin'])
def job_application_list_admin(request):
    """Admin view to list all job applications"""
    applications = JobApplication.objects.all()
    return render(request, 'students/admin/job_application_list.html', {'applications': applications})


def student_results_public_lookup(request):
    """Public portal to search and view exam results by student register number"""
    from django.contrib import messages
    from django.db.models import Sum, Q
    
    # Get all published exams
    published_exams = ExamType.objects.filter(is_published=True).order_by('order', 'name')
    
    student_id = request.GET.get('student_id', '').strip()
    selected_exam_id = request.GET.get('exam_type_id', '').strip()
    
    student = None
    enrollment = None
    results_by_exam = {}
    
    if student_id:
        try:
            student = Student.objects.get(student_id__iexact=student_id, is_active=True)
            
            # Find student enrollment (prefer active academic year)
            active_year = AcademicYear.objects.filter(is_active=True).first()
            if active_year:
                enrollment = Enrollment.objects.filter(student=student, academic_year=active_year).select_related('grade', 'division', 'section').first()
            
            if not enrollment:
                enrollment = Enrollment.objects.filter(student=student).select_related('grade', 'division', 'section').order_by('-academic_year__start_date').first()
                
            # Filter published exams by student's section if exam is section-specific
            exams_to_query = published_exams
            if enrollment and enrollment.section:
                exams_to_query = exams_to_query.filter(Q(section=enrollment.section) | Q(section__isnull=True))
                
            if selected_exam_id:
                try:
                    selected_exam_id_int = int(selected_exam_id)
                    exams_to_query = exams_to_query.filter(id=selected_exam_id_int)
                except ValueError:
                    pass
                    
            for exam in exams_to_query:
                # Fetch mark entries
                mark_entries = MarkEntry.objects.filter(
                    student=student,
                    exam_type=exam
                ).select_related('subject').order_by('subject__subject_type', 'subject__name')
                
                if mark_entries.exists():
                    overrides_max = {
                        esm.subject_id: esm.max_marks
                        for esm in ExamSubjectMaxMark.objects.filter(exam_type=exam)
                    }
                    overrides_pass = {
                        esm.subject_id: esm.pass_marks
                        for esm in ExamSubjectMaxMark.objects.filter(exam_type=exam, pass_marks__isnull=False)
                    }
                    has_failed = False
                    for entry in mark_entries:
                        ov_max = overrides_max.get(entry.subject_id)
                        if ov_max is not None and ov_max > 0:
                            entry.max_marks = ov_max
                        elif entry.subject and entry.subject.max_marks:
                            entry.max_marks = entry.subject.max_marks

                        ov_pass = overrides_pass.get(entry.subject_id)
                        if ov_pass is not None and ov_pass >= 0:
                            entry.pass_marks = ov_pass
                        elif entry.subject and entry.subject.pass_marks is not None:
                            entry.pass_marks = entry.subject.pass_marks

                        if not entry.is_passed:
                            has_failed = True

                    total_obtained = sum(entry.marks_obtained for entry in mark_entries if not entry.is_absent)
                    total_max = sum(entry.max_marks for entry in mark_entries)
                    overall_percentage = (total_obtained / total_max * 100) if total_max > 0 else 0
                    
                    if has_failed:
                        overall_grade = 'F'
                        overall_status = 'FAILED'
                    else:
                        pct = float(overall_percentage)
                        if pct >= 90:
                            overall_grade = 'A+'
                        elif pct >= 80:
                            overall_grade = 'A'
                        elif pct >= 70:
                            overall_grade = 'B+'
                        elif pct >= 60:
                            overall_grade = 'B'
                        elif pct >= 50:
                            overall_grade = 'C+'
                        elif pct >= 40:
                            overall_grade = 'C'
                        else:
                            overall_grade = 'F'
                        overall_status = 'PASSED' if overall_grade != 'F' else 'FAILED'
                        
                    # Split into Hadiya and Division subjects
                    hadiya_marks = [e for e in mark_entries if e.subject.subject_type == 'hadiya']
                    division_marks = [e for e in mark_entries if e.subject.subject_type == 'division']
                    
                    results_by_exam[exam] = {
                        'mark_entries': mark_entries,
                        'hadiya_marks': hadiya_marks,
                        'division_marks': division_marks,
                        'total_obtained': total_obtained,
                        'total_max': total_max,
                        'percentage': overall_percentage,
                        'overall_grade': overall_grade,
                        'overall_status': overall_status,
                        'has_failed': has_failed,
                    }
                    
            if not results_by_exam and selected_exam_id:
                messages.warning(request, f"No results found for student '{student_id}' in the selected exam.")
            elif not results_by_exam:
                messages.warning(request, f"No published exam results found for student '{student_id}'.")
                
        except Student.DoesNotExist:
            messages.error(request, f"Invalid Register Number: '{student_id}' not found.")
            
    context = {
        'published_exams': published_exams,
        'student_id': student_id,
        'selected_exam_id': selected_exam_id,
        'student': student,
        'enrollment': enrollment,
        'results_by_exam': results_by_exam,
    }
    return render(request, 'students/results_lookup.html', context)


@role_required(['admin', 'teacher', 'accountant'])
def examination_dashboard(request):
    total_exams = ExamType.objects.count()
    published_exams = ExamType.objects.filter(is_published=True).count()
    draft_exams = total_exams - published_exams
    total_subjects = Subject.objects.count()
    total_mark_entries = MarkEntry.objects.count()
    
    context = {
        'total_exams': total_exams,
        'published_exams': published_exams,
        'draft_exams': draft_exams,
        'total_subjects': total_subjects,
        'total_mark_entries': total_mark_entries,
    }
    return render(request, 'students/examination_dashboard.html', context)


@role_required(['admin', 'teacher'])
def monthly_attendance_select(request):
    """Select Month, Year, Class, and Type for Monthly Attendance Grid"""
    active_year = AcademicYear.objects.filter(is_active=True).first()
    if not active_year:
        messages.error(request, 'Please set an active academic year to mark attendance.')
        return redirect('students:home')
        
    today = date.today()
    month = int(request.GET.get('month', today.month))
    year = int(request.GET.get('year', today.year))
    attendance_type = request.GET.get('type', 'daily')
    period_id = request.GET.get('period')
    activity_id = request.GET.get('activity')
    
    grades = Grade.objects.all().order_by('order', 'name')
    divisions = Division.objects.all()
    periods = Period.objects.all()
    activities = Activity.objects.filter(date__year=year, date__month=month) if month else Activity.objects.none()
    
    import calendar
    months_list = [{'value': i, 'name': calendar.month_name[i]} for i in range(1, 13)]
    
    if request.GET.get('grade'):
        grade_id = request.GET.get('grade')
        division_id = request.GET.get('division') or '0'
        params = [
            f"month={month}",
            f"year={year}",
            f"type={attendance_type}"
        ]
        if period_id: params.append(f"period={period_id}")
        if activity_id: params.append(f"activity={activity_id}")
        
        url = reverse('students:monthly_attendance_grid', kwargs={'grade_id': grade_id, 'division_id': division_id})
        return redirect(f"{url}?{'&'.join(params)}")
        
    context = {
        'grades': grades,
        'divisions': divisions,
        'periods': periods,
        'activities': activities,
        'selected_month': month,
        'selected_year': year,
        'selected_type': attendance_type,
        'selected_period': period_id,
        'selected_activity': activity_id,
        'months': months_list,
        'years': range(today.year - 5, today.year + 6),
    }
    return render(request, 'students/monthly_attendance_select.html', context)


@role_required(['admin', 'teacher'])
def monthly_attendance_grid(request, grade_id, division_id):
    """Monthly Attendance Grid for a class"""
    import calendar
    active_year = AcademicYear.objects.filter(is_active=True).first()
    if not active_year:
        messages.error(request, 'Please set an active academic year to mark attendance.')
        return redirect('students:home')

    grade_obj = get_object_or_404(Grade, id=grade_id)
    actual_division_id = None if division_id == 0 else division_id
    
    # Get enrollments for this class
    enrollments = Enrollment.objects.filter(
        academic_year=active_year, 
        student__is_active=True, 
        grade=grade_obj
    ).select_related('student', 'division', 'section')
    
    if actual_division_id:
        enrollments = enrollments.filter(division_id=actual_division_id)
        division = get_object_or_404(Division, id=actual_division_id)
        class_name = f"{grade_obj.name} - {division.name}"
    else:
        enrollments = enrollments.filter(division__isnull=True)
        class_name = f"{grade_obj.name} - No Division"

    section_name = grade_obj.section.name if grade_obj.section else "No Section"

    # Month and Year parameters
    today = date.today()
    month = int(request.GET.get('month', today.month))
    year = int(request.GET.get('year', today.year))
    attendance_type = request.GET.get('type', 'daily')
    period_id = request.GET.get('period')
    activity_id = request.GET.get('activity')

    # Get all days in the month
    num_days = calendar.monthrange(year, month)[1]
    
    # Get holidays for this month
    from students.models import Holiday
    holidays = Holiday.objects.filter(date__year=year, date__month=month)
    if grade_obj:
        holidays = holidays.filter(Q(grades__isnull=True) | Q(grades=grade_obj)).distinct()
    holiday_map = {h.date: h.title for h in holidays.filter(is_working_day=False)}
    working_override_map = {h.date: h.title for h in holidays.filter(is_working_day=True)}
    
    periods = Period.objects.all()
    activities = Activity.objects.filter(date__year=year, date__month=month)
    
    selected_period = None
    if period_id:
        selected_period = get_object_or_404(Period, id=period_id)
        
    selected_activity = None
    if activity_id:
        selected_activity = get_object_or_404(Activity, id=activity_id)

    # Base filter for attendance query
    attendance_filter = {
        'enrollment__in': enrollments,
        'date__year': year,
        'date__month': month,
        'attendance_type': attendance_type,
    }
    if attendance_type == 'period' and period_id:
        attendance_filter['period_id'] = period_id
    elif attendance_type == 'activity' and activity_id:
        attendance_filter['activity_id'] = activity_id
    else:
        attendance_filter['period__isnull'] = True
        attendance_filter['activity__isnull'] = True

    # Get existing attendances in this month for these enrollments
    attendances = Attendance.objects.filter(**attendance_filter)
    
    # Organize attendance by student_id and date
    attendance_map = {}
    for att in attendances:
        if att.student_id not in attendance_map:
            attendance_map[att.student_id] = {}
        attendance_map[att.student_id][att.date] = att.status

    # Identify which days already have some attendance marked
    days_with_attendance = set(attendances.values_list('date', flat=True))

    # Generate dates list with metadata
    dates_meta = []
    for d in range(1, num_days + 1):
        curr_date = date(year, month, d)
        weekday = curr_date.weekday()
        
        is_sunday = weekday == 6
        is_second_saturday = (weekday == 5 and 8 <= d <= 14)
        is_manual_holiday = curr_date in holiday_map
        is_working_override = curr_date in working_override_map
        is_holiday = (is_sunday or is_second_saturday or is_manual_holiday) and not is_working_override
        holiday_type = (
            '' if is_working_override
            else holiday_map[curr_date] if is_manual_holiday
            else 'Sunday' if is_sunday
            else 'Second Saturday' if is_second_saturday
            else ''
        )
        
        is_future = curr_date > today
        
        # Pre-select "Mark Day" if it already has attendance, OR if it's today/past and NOT a holiday
        should_mark = curr_date in days_with_attendance or (not is_future and not is_holiday)
        
        dates_meta.append({
            'date': curr_date,
            'day_num': d,
            'day_name': curr_date.strftime('%a'),
            'is_holiday': is_holiday,
            'holiday_type': holiday_type,
            'is_future': is_future,
            'should_mark': should_mark,
        })

    if request.method == 'POST':
        marked_by = request.user.get_full_name() or request.user.username or "Admin"
        updated_days = 0
        
        for dm in dates_meta:
            curr_date = dm['date']
            if dm['is_future']:
                continue
            
            # Check if this day is selected to be marked
            mark_day_key = f"mark_day_{curr_date.isoformat()}"
            should_save = mark_day_key in request.POST
            
            if should_save:
                # Update or create attendance for all students for this day
                for enrollment in enrollments:
                    student = enrollment.student
                    
                    # The checkbox name for the student on this day
                    student_att_key = f"att_{student.id}_{curr_date.isoformat()}"
                    
                    status = 'present' if student_att_key in request.POST else 'absent'
                    
                    filter_kwargs = {
                        'student': student,
                        'enrollment': enrollment,
                        'date': curr_date,
                        'attendance_type': attendance_type,
                    }
                    if attendance_type == 'period':
                        filter_kwargs['period'] = selected_period
                    elif attendance_type == 'activity':
                        filter_kwargs['activity'] = selected_activity
                    else:
                        filter_kwargs['period__isnull'] = True
                        filter_kwargs['activity__isnull'] = True

                    Attendance.objects.update_or_create(
                        defaults={
                            'status': status,
                            'marked_by': marked_by,
                        },
                        **filter_kwargs
                    )
                updated_days += 1
            else:
                # If they UNCHECKED a day that previously had attendance, we delete it
                if curr_date in days_with_attendance:
                    delete_filter = {
                        'enrollment__in': enrollments,
                        'date': curr_date,
                        'attendance_type': attendance_type,
                    }
                    if attendance_type == 'period' and period_id:
                        delete_filter['period_id'] = period_id
                    elif attendance_type == 'activity' and activity_id:
                        delete_filter['activity_id'] = activity_id
                    else:
                        delete_filter['period__isnull'] = True
                        delete_filter['activity__isnull'] = True
                        
                    Attendance.objects.filter(**delete_filter).delete()
                    updated_days += 1

        messages.success(request, f'Attendance saved successfully for {updated_days} days.')
        
        # Redirect back to grid
        params = [
            f"month={month}",
            f"year={year}",
            f"type={attendance_type}"
        ]
        if period_id: params.append(f"period={period_id}")
        if activity_id: params.append(f"activity={activity_id}")
        
        url = reverse('students:monthly_attendance_grid', kwargs={'grade_id': grade_id, 'division_id': division_id})
        return redirect(f"{url}?{'&'.join(params)}")

    months_list = [{'value': i, 'name': calendar.month_name[i]} for i in range(1, 13)]
    grades = Grade.objects.all().order_by('order', 'name')
    divisions = Division.objects.all()

    context = {
        'grade_id': int(grade_id),
        'division_id': int(division_id),
        'class_name': class_name,
        'section_name': section_name,
        'enrollments': enrollments,
        'dates_meta': dates_meta,
        'attendance_map': attendance_map,
        'current_month': month,
        'current_year': year,
        'attendance_type': attendance_type,
        'selected_period': period_id,
        'selected_activity': activity_id,
        'periods': periods,
        'activities': activities,
        'months': months_list,
        'years': range(today.year - 5, today.year + 6),
        'grades': grades,
        'divisions': divisions,
        'today': today,
    }
    return render(request, 'students/monthly_attendance_grid.html', context)


# ==========================================
# Face Recognition Attendance Views
# ==========================================

import json
import math
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.shortcuts import get_object_or_404, render, redirect
from django.http import JsonResponse
from django.utils import timezone
from .models import Student, StudentFace, Attendance, Enrollment, Grade, Division, Section, AcademicYear

@role_required(['admin', 'teacher', 'ntstaff'])
def register_face(request, pk):
    """Render face registration page for a specific student"""
    student = get_object_or_404(Student, id=pk)
    face_profile = getattr(student, 'face_profile', None)
    context = {
        'student': student,
        'face_profile': face_profile,
    }
    return render(request, 'students/register_face.html', context)

@role_required(['admin', 'teacher', 'ntstaff'])
@require_POST
def save_face_profile(request, pk):
    """Save face embedding vector and base64 snapshot for a student"""
    student = get_object_or_404(Student, id=pk)
    try:
        data = json.loads(request.body)
        embedding = data.get('embedding')
        photo = data.get('photo') # base64 image data string
        
        if not embedding or not isinstance(embedding, list) or len(embedding) != 128:
            return JsonResponse({'success': False, 'error': 'Invalid embedding data. Must be a 128-float array.'}, status=400)
            
        if not photo:
            return JsonResponse({'success': False, 'error': 'Photo snapshot is required.'}, status=400)
            
        # Update or create face profile
        face_profile, created = StudentFace.objects.update_or_create(
            student=student,
            defaults={
                'embedding': json.dumps(embedding),
                'photo': photo
            }
        )
        return JsonResponse({'success': True, 'message': 'Face profile saved successfully!'})
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Malformed JSON body.'}, status=400)
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)

@role_required(['admin', 'teacher', 'ntstaff'])
def face_attendance_scanner(request):
    """Renders the webcam scanner dashboard for marking attendance by face"""
    grades = Grade.objects.all().order_by('order', 'name')
    divisions = Division.objects.all()
    sections = Section.objects.all().order_by('order', 'name')
    
    context = {
        'grades': grades,
        'divisions': divisions,
        'sections': sections,
    }
    return render(request, 'students/face_attendance_scanner.html', context)

@role_required(['admin', 'teacher', 'ntstaff'])
@require_POST
def mark_face_attendance_ajax(request):
    """Compare scanned face embedding against database and mark attendance"""
    try:
        data = json.loads(request.body)
        input_emb = data.get('embedding')
        
        grade_id = data.get('grade_id')
        division_id = data.get('division_id')
        section_id = data.get('section_id')
        
        if not input_emb or not isinstance(input_emb, list) or len(input_emb) != 128:
            return JsonResponse({'success': False, 'error': 'Invalid face embedding.'}, status=400)
            
        # Filter student faces based on grade/division/section filters to narrow down search if provided
        face_profiles = StudentFace.objects.all().select_related('student')
        
        # Build candidate filter list
        if grade_id or division_id or section_id:
            active_year = AcademicYear.objects.filter(is_active=True).first()
            if active_year:
                enrollments = Enrollment.objects.filter(academic_year=active_year)
                if grade_id:
                    enrollments = enrollments.filter(grade_id=grade_id)
                if division_id:
                    enrollments = enrollments.filter(division_id=division_id)
                if section_id:
                    enrollments = enrollments.filter(section_id=section_id)
                
                candidate_student_ids = enrollments.values_list('student_id', flat=True)
                face_profiles = face_profiles.filter(student_id__in=candidate_student_ids)
        
        best_match = None
        min_distance = 0.5 # Threshold for face-api.js euclidean distance (0.6 is default, 0.5 is safe for security)
        
        for fp in face_profiles:
            try:
                db_emb = json.loads(fp.embedding)
                # Compute Euclidean Distance
                dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(input_emb, db_emb)))
                if dist < min_distance:
                    min_distance = dist
                    best_match = fp
            except Exception:
                continue
                
        if not best_match:
            return JsonResponse({'success': False, 'error': 'Unknown face. Student not found.'}, status=200)
            
        student = best_match.student
        
        # Verify enrollment for active year
        active_year = AcademicYear.objects.filter(is_active=True).first()
        if not active_year:
            return JsonResponse({'success': False, 'error': 'No active academic year is configured.'}, status=400)
            
        enrollment = student.enrollments.filter(academic_year=active_year).first()
        if not enrollment:
            return JsonResponse({'success': False, 'error': f'Student is not enrolled in the active academic year {active_year.name}.'}, status=400)
            
        today = timezone.now().date()
        
        # Check if already marked present
        attendance_exists = Attendance.objects.filter(
            student=student,
            date=today,
            attendance_type='daily'
        ).exists()
        
        if attendance_exists:
            return JsonResponse({
                'success': True,
                'already_marked': True,
                'student_id': student.student_id,
                'name': student.full_name,
                'class': enrollment.class_name,
                'photo': best_match.photo,
                'message': f'{student.full_name} is already marked present today.'
            })
            
        # Mark attendance
        marked_by_user = request.user.get_full_name() or request.user.username
        Attendance.objects.create(
            student=student,
            enrollment=enrollment,
            date=today,
            attendance_type='daily',
            status='present',
            marked_by=marked_by_user,
            remarks='Marked by Face Recognition Scanner'
        )
        
        return JsonResponse({
            'success': True,
            'already_marked': False,
            'student_id': student.student_id,
            'name': student.full_name,
            'class': enrollment.class_name,
            'photo': best_match.photo,
            'message': f'Attendance marked for {student.full_name} successfully!'
        })
        
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid request body.'}, status=400)
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@role_required(['admin', 'teacher'])
def holiday_list(request):
    """View to list existing manual holidays and handle creation of new ones with class applicability and date range support"""
    from .models import Holiday, Grade
    from datetime import date, timedelta
    from django.db.models import Q
    
    if request.method == 'POST':
        # Only admin is allowed to write changes (teacher is read-only)
        if request.user.profile.role != 'admin' and not request.user.is_superuser:
            messages.error(request, "Only administrators are allowed to create holidays.")
            return redirect('students:holiday_list')
            
        date_str = request.POST.get('date')
        end_date_str = request.POST.get('end_date')
        title = request.POST.get('title', '').strip()
        is_optional = request.POST.get('is_optional') == 'on'
        is_working_day = request.POST.get('is_working_day') == 'on'
        selected_grade_ids = request.POST.getlist('grades')
        
        if not date_str or not title:
            messages.error(request, "Start date and title are required fields.")
            return redirect('students:holiday_list')
            
        try:
            start_d = date.fromisoformat(date_str)
            end_d = date.fromisoformat(end_date_str) if end_date_str else start_d

            if end_d < start_d:
                messages.error(request, "End date cannot be earlier than start date.")
                return redirect('students:holiday_list')

            curr = start_d
            saved_count = 0
            while curr <= end_d:
                holiday_obj, created = Holiday.objects.get_or_create(
                    date=curr,
                    defaults={'title': title, 'is_optional': is_optional, 'is_working_day': is_working_day}
                )
                if not created:
                    holiday_obj.title = title
                    holiday_obj.is_optional = is_optional
                    holiday_obj.is_working_day = is_working_day
                    holiday_obj.save()

                if selected_grade_ids:
                    holiday_obj.grades.set(selected_grade_ids)
                else:
                    holiday_obj.grades.clear()

                saved_count += 1
                curr += timedelta(days=1)

            if saved_count == 1:
                messages.success(request, f"Holiday '{title}' saved successfully!")
            else:
                messages.success(request, f"Holiday '{title}' saved for {saved_count} days ({start_d.strftime('%b %d')} - {end_d.strftime('%b %d, %Y')})!")
        except Exception as e:
            messages.error(request, f"Error creating holiday: {str(e)}")
            
        return redirect('students:holiday_list')
        
    # GET request
    from django.db.models import Count, Min, Max
    holidays = Holiday.objects.all().prefetch_related('grades').order_by('-date')
    grades = Grade.objects.all().order_by('order', 'name')
    holiday_summary_by_title = Holiday.objects.values('title').annotate(
        total_days=Count('id'),
        min_date=Min('date'),
        max_date=Max('date')
    ).order_by('title')

    context = {
        'holidays': holidays,
        'grades': grades,
        'holiday_summary_by_title': holiday_summary_by_title,
    }
    return render(request, 'students/holiday_list.html', context)


@role_required(['admin'])
@require_POST
def holiday_delete(request, pk):
    """View to delete a custom holiday"""
    from .models import Holiday
    holiday = get_object_or_404(Holiday, pk=pk)
    title = holiday.title
    date_val = holiday.date
    try:
        holiday.delete()
        messages.success(request, f"Holiday '{title}' ({date_val}) deleted successfully.")
    except Exception as e:
        messages.error(request, f"Error deleting holiday: {str(e)}")
        
    return redirect('students:holiday_list')


@role_required(['admin'])
@require_POST
def holiday_bulk_delete(request):
    """Bulk delete holidays selected by checkboxes"""
    from .models import Holiday
    selected_ids = request.POST.getlist('selected_holidays')
    if not selected_ids:
        messages.warning(request, "No holidays were selected for deletion.")
        return redirect('students:holiday_list')

    try:
        qs = Holiday.objects.filter(id__in=selected_ids)
        count = qs.count()
        qs.delete()
        messages.success(request, f"Successfully deleted {count} selected holiday{'s' if count != 1 else ''}.")
    except Exception as e:
        messages.error(request, f"Error deleting selected holidays: {str(e)}")

    return redirect('students:holiday_list')


@role_required(['admin'])
@require_POST
def holiday_delete_by_name(request):
    """Delete all holidays matching a specific title / occasion name"""
    from .models import Holiday
    title = request.POST.get('title', '').strip()
    if not title:
        messages.warning(request, "Please specify or select a holiday title/name to delete.")
        return redirect('students:holiday_list')

    try:
        matching = Holiday.objects.filter(title__iexact=title)
        count = matching.count()
        if count == 0:
            messages.warning(request, f"No holidays found with title '{title}'.")
        else:
            matching.delete()
            messages.success(request, f"Successfully deleted all {count} holiday{'s' if count != 1 else ''} titled '{title}'.")
    except Exception as e:
        messages.error(request, f"Error deleting holidays: {str(e)}")

    return redirect('students:holiday_list')


@role_required(['admin'])
@require_POST
def holiday_delete_by_range(request):
    """Delete all holidays falling within a specific date range"""
    from .models import Holiday
    from datetime import date
    start_str = request.POST.get('start_date', '').strip()
    end_str = request.POST.get('end_date', '').strip()
    title_filter = request.POST.get('title_filter', '').strip()

    if not start_str or not end_str:
        messages.warning(request, "Both start date and end date are required for range deletion.")
        return redirect('students:holiday_list')

    try:
        start_d = date.fromisoformat(start_str)
        end_d = date.fromisoformat(end_str)
        if end_d < start_d:
            messages.error(request, "End date cannot be earlier than start date.")
            return redirect('students:holiday_list')

        qs = Holiday.objects.filter(date__gte=start_d, date__lte=end_d)
        if title_filter:
            qs = qs.filter(title__icontains=title_filter)

        count = qs.count()
        if count == 0:
            messages.warning(request, f"No holidays found between {start_d.strftime('%b %d, %Y')} and {end_d.strftime('%b %d, %Y')}.")
        else:
            qs.delete()
            extra_txt = f" matching '{title_filter}'" if title_filter else ""
            messages.success(request, f"Successfully deleted {count} holiday{'s' if count != 1 else ''}{extra_txt} between {start_d.strftime('%b %d, %Y')} and {end_d.strftime('%b %d, %Y')}.")
    except Exception as e:
        messages.error(request, f"Error deleting holiday range: {str(e)}")

    return redirect('students:holiday_list')


# ==========================================


@role_required(['admin', 'teacher'])
def working_days_calendar(request):
    """
    Dedicated view to track and inspect working days, non-working days (holidays/Sundays),
    and attendance-marked vs NOT-marked working days across any selected month, year, and class.
    """
    import calendar
    from datetime import date, timedelta
    from .models import Grade, AcademicYear, Holiday, Attendance, Enrollment, Division
    from django.db.models import Q, Count

    today = date.today()
    grades = Grade.objects.all().order_by('order', 'name')
    active_year = AcademicYear.objects.filter(is_active=True).first()

    # Filters
    selected_grade_id = request.GET.get('grade', '').strip()
    selected_grade = Grade.objects.filter(id=selected_grade_id).first() if selected_grade_id else None

    # Month and Year selection (defaults to current month and year)
    try:
        selected_month = int(request.GET.get('month', today.month))
        selected_year = int(request.GET.get('year', today.year))
    except (ValueError, TypeError):
        selected_month = today.month
        selected_year = today.year

    if selected_month < 1 or selected_month > 12:
        selected_month = today.month

    # Number of days in the month
    num_days = calendar.monthrange(selected_year, selected_month)[1]
    month_start = date(selected_year, selected_month, 1)
    month_end = date(selected_year, selected_month, num_days)

    # Calculate holiday dates for this month and grade
    holiday_dates = get_holiday_dates(month_start, month_end, grade=selected_grade)

    # Also fetch holiday titles for labeling reasons
    holidays_qs = Holiday.objects.filter(date__gte=month_start, date__lte=month_end)
    if selected_grade:
        holidays_qs = holidays_qs.filter(Q(grades__isnull=True) | Q(grades=selected_grade)).distinct()
    holiday_title_map = {h.date: h for h in holidays_qs}

    # Query attendance records marked in this month
    att_filter = Q(date__gte=month_start, date__lte=month_end)
    if selected_grade:
        att_filter &= Q(enrollment__grade=selected_grade)
    
    # Dates that have at least one attendance entry marked
    marked_dates_counts = dict(
        Attendance.objects.filter(att_filter)
        .values('date')
        .annotate(total=Count('id'))
        .values_list('date', 'total')
    )

    # Build day-by-day registry
    days_data = []
    total_working = 0
    total_non_working = 0
    total_sundays = 0
    total_second_saturdays = 0
    total_custom_holidays = 0
    total_marked_working = 0
    total_unmarked_working = 0

    unmarked_working_days = []

    curr = month_start
    while curr <= month_end:
        is_holiday = curr in holiday_dates
        weekday_num = curr.weekday()
        weekday_name = curr.strftime('%A')
        is_sunday = (weekday_num == 6)
        
        # Second saturday check (always falls on days 8 through 14)
        is_second_sat = (weekday_num == 5 and 8 <= curr.day <= 14)

        reason = ""
        reason_type = ""

        if curr in holiday_title_map:
            h_obj = holiday_title_map[curr]
            classes_str = h_obj.applicable_grades_display
            if h_obj.is_working_day:
                reason = f"Special Working Day: {h_obj.title} ({classes_str})"
                reason_type = "Working Day Override"
            else:
                reason = f"{h_obj.title} ({classes_str})"
                reason_type = "Institutional Holiday"
                total_custom_holidays += 1
        elif is_sunday:
            reason = "Sunday (Weekly Off)"
            reason_type = "Sunday"
            total_sundays += 1
        elif is_second_sat:
            reason = "Second Saturday (Official Non-Working)"
            reason_type = "2nd Saturday"
            total_second_saturdays += 1

        is_marked = curr in marked_dates_counts
        marked_count = marked_dates_counts.get(curr, 0)
        is_past_or_today = (curr <= today)

        if is_holiday:
            total_non_working += 1
            status = 'non_working'
            att_status = 'holiday'
        else:
            total_working += 1
            status = 'working'
            if is_marked:
                att_status = 'marked'
                total_marked_working += 1
            else:
                if is_past_or_today:
                    att_status = 'unmarked'
                    total_unmarked_working += 1
                else:
                    att_status = 'upcoming'

        day_dict = {
            'date': curr,
            'day': curr.day,
            'weekday': weekday_name,
            'weekday_short': curr.strftime('%a'),
            'status': status,
            'att_status': att_status,
            'is_marked': is_marked,
            'marked_count': marked_count,
            'reason': reason,
            'reason_type': reason_type,
            'is_today': (curr == today),
            'is_past': (curr <= today),
        }

        if att_status == 'unmarked':
            unmarked_working_days.append(day_dict)

        days_data.append(day_dict)
        curr += timedelta(days=1)

    # Build calendar weeks grid (Sunday to Saturday)
    cal = calendar.Calendar(firstweekday=6)
    month_calendar_matrix = []
    days_dict = {d['day']: d for d in days_data}

    for week in cal.monthdayscalendar(selected_year, selected_month):
        week_days = []
        for day_num in week:
            if day_num == 0:
                week_days.append(None)
            else:
                week_days.append(days_dict.get(day_num))
        month_calendar_matrix.append(week_days)

    # Class-wise comparison summary for this month
    class_summaries = []
    for g in grades:
        g_holidays = get_holiday_dates(month_start, month_end, grade=g)
        g_non_working = len([d for d in g_holidays if month_start <= d <= month_end])
        g_working = num_days - g_non_working

        # Count how many of these working days are marked for this grade
        g_marked_dates = set(
            Attendance.objects.filter(
                date__gte=month_start, date__lte=month_end, enrollment__grade=g
            ).values_list('date', flat=True).distinct()
        )
        
        # Working days that are past or today
        g_past_working = [
            month_start + timedelta(days=i)
            for i in range(num_days)
            if (month_start + timedelta(days=i)) <= today and (month_start + timedelta(days=i)) not in g_holidays
        ]
        g_marked_count = len([d for d in g_past_working if d in g_marked_dates])
        g_unmarked_count = len(g_past_working) - g_marked_count

        class_summaries.append({
            'grade': g,
            'working_days': g_working,
            'non_working_days': g_non_working,
            'marked_count': g_marked_count,
            'unmarked_count': g_unmarked_count,
        })

    # Available years dropdown (current year - 2 to + 2)
    years_list = list(range(today.year - 2, today.year + 3))
    months_list = [(i, calendar.month_name[i]) for i in range(1, 13)]

    # Month name
    month_name = calendar.month_name[selected_month]

    context = {
        'days_data': days_data,
        'unmarked_working_days': unmarked_working_days,
        'month_calendar_matrix': month_calendar_matrix,
        'selected_month': selected_month,
        'selected_year': selected_year,
        'month_name': month_name,
        'num_days': num_days,
        'total_working': total_working,
        'total_non_working': total_non_working,
        'total_sundays': total_sundays,
        'total_second_saturdays': total_second_saturdays,
        'total_custom_holidays': total_custom_holidays,
        'total_marked_working': total_marked_working,
        'total_unmarked_working': total_unmarked_working,
        'grades': grades,
        'selected_grade': selected_grade,
        'class_summaries': class_summaries,
        'years_list': years_list,
        'months_list': months_list,
        'today': today,
    }
    return render(request, 'students/working_days_calendar.html', context)


# ==========================================
# STUDENT CREDENTIALS MANAGEMENT (ADMIN ONLY)
# ==========================================

@role_required(['admin'])
def student_credentials_list(request):
    """
    Admin-only page to view, search, filter, manage, and reset student login credentials.
    """
    query = request.GET.get('q', '').strip()
    grade_id = request.GET.get('grade', '').strip()
    division_id = request.GET.get('division', '').strip()
    status_filter = request.GET.get('status', '').strip()

    active_year = AcademicYear.objects.filter(is_active=True).first()

    students_qs = Student.objects.filter(is_active=True).select_related(
        'user_profile',
        'user_profile__user'
    ).prefetch_related(
        'enrollments',
        'enrollments__grade',
        'enrollments__division',
        'enrollments__academic_year'
    ).order_by('first_name', 'last_name')

    # Search filter
    if query:
        students_qs = students_qs.filter(
            models.Q(student_id__icontains=query) |
            models.Q(first_name__icontains=query) |
            models.Q(last_name__icontains=query) |
            models.Q(user_profile__user__username__icontains=query)
        )

    # Grade & Division filters
    if grade_id:
        students_qs = students_qs.filter(enrollments__grade_id=grade_id)
    if division_id:
        students_qs = students_qs.filter(enrollments__division_id=division_id)

    if active_year and (grade_id or division_id):
        students_qs = students_qs.filter(enrollments__academic_year=active_year)

    students_qs = students_qs.distinct()

    all_students_list = list(students_qs)
    total_students = len(all_students_list)
    linked_count = sum(1 for s in all_students_list if hasattr(s, 'user_profile') and s.user_profile and s.user_profile.user)
    unlinked_count = total_students - linked_count

    # Sort students by Class (Grade) & Division first
    def get_sort_key(s):
        enrollment = s.current_enrollment
        if enrollment and enrollment.grade:
            g_order = getattr(enrollment.grade, 'order', 999) or 999
            g_name = enrollment.grade.name
            d_name = enrollment.division.name if enrollment.division else "No Division"
            return (g_order, g_name, d_name, s.first_name, s.last_name)
        return (9999, "ZZZ", "ZZZ", s.first_name, s.last_name)

    all_students_list.sort(key=get_sort_key)

    # Status Filter
    if status_filter == 'linked':
        all_students_list = [s for s in all_students_list if hasattr(s, 'user_profile') and s.user_profile and s.user_profile.user]
    elif status_filter == 'unlinked':
        all_students_list = [s for s in all_students_list if not (hasattr(s, 'user_profile') and s.user_profile and s.user_profile.user)]
    elif status_filter == 'active':
        all_students_list = [s for s in all_students_list if hasattr(s, 'user_profile') and s.user_profile and s.user_profile.user and s.user_profile.user.is_active]
    elif status_filter == 'inactive':
        all_students_list = [s for s in all_students_list if hasattr(s, 'user_profile') and s.user_profile and s.user_profile.user and not s.user_profile.user.is_active]

    grades = Grade.objects.all().order_by('order', 'name')
    divisions = Division.objects.all().order_by('name')

    context = {
        'students': all_students_list,
        'total_students': total_students,
        'linked_count': linked_count,
        'unlinked_count': unlinked_count,
        'grades': grades,
        'divisions': divisions,
        'query': query,
        'selected_grade': grade_id,
        'selected_division': division_id,
        'selected_status': status_filter,
    }

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.GET.get('ajax') == '1':
        return render(request, 'students/partials/student_credentials_body.html', context)

    return render(request, 'students/student_credentials_list.html', context)


def generate_random_password(length=5):
    """Generate a clean 5-character simple random password"""
    import secrets
    chars = "23456789abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ"
    return "".join(secrets.choice(chars) for _ in range(length))


@role_required(['admin'])
@require_POST
def student_credential_create(request, student_id):
    """Create or link user credentials for a specific student"""
    student = get_object_or_404(Student, pk=student_id)
    
    if hasattr(student, 'user_profile') and student.user_profile and student.user_profile.user:
        messages.error(request, f"Student {student.full_name} already has a linked user account.")
        return redirect('students:student_credentials_list')

    username = request.POST.get('username', '').strip()
    password = request.POST.get('password', '').strip()
    password_mode = request.POST.get('password_mode', '').strip()

    if password_mode == 'random' or not password:
        password = generate_random_password(5)

    if not username:
        messages.error(request, "Username is required.")
        return redirect('students:student_credentials_list')

    if User.objects.filter(username=username).exists():
        messages.error(request, f"Username '{username}' is already taken.")
        return redirect('students:student_credentials_list')

    try:
        user = User.objects.create_user(
            username=username,
            password=password,
            first_name=student.first_name,
            last_name=student.last_name,
            email=student.email or ''
        )
        
        profile, created = UserProfile.objects.get_or_create(user=user)
        profile.role = 'student'
        profile.student_record = student
        profile.initial_password = password
        profile.save()

        messages.success(request, f"Login account created successfully for {student.full_name} (Username: {username}, Password: {password}).")
    except Exception as e:
        messages.error(request, f"Error creating credentials: {str(e)}")

    return redirect('students:student_credentials_list')


@role_required(['admin'])
@require_POST
def student_credential_reset_password(request, student_id):
    """Reset password for a student's linked user account"""
    student = get_object_or_404(Student, pk=student_id)
    
    if not (hasattr(student, 'user_profile') and student.user_profile and student.user_profile.user):
        messages.error(request, f"Student {student.full_name} does not have a linked user account.")
        return redirect('students:student_credentials_list')

    new_password = request.POST.get('new_password', '').strip()
    password_mode = request.POST.get('password_mode', '').strip()

    if password_mode == 'random' or not new_password:
        new_password = generate_random_password(5)

    user = student.user_profile.user
    user.set_password(new_password)
    user.save()

    profile = student.user_profile
    profile.initial_password = new_password
    profile.save()

    messages.success(request, f"Password successfully reset for {student.full_name} (Username: {user.username}, New Password: {new_password}).")
    return redirect('students:student_credentials_list')


@role_required(['admin'])
@require_POST
def student_credential_toggle_status(request, student_id):
    """Toggle user active / inactive status for a student account"""
    student = get_object_or_404(Student, pk=student_id)
    
    if not (hasattr(student, 'user_profile') and student.user_profile and student.user_profile.user):
        messages.error(request, f"Student {student.full_name} does not have a linked user account.")
        return redirect('students:student_credentials_list')

    user = student.user_profile.user
    user.is_active = not user.is_active
    user.save()

    status_str = "activated" if user.is_active else "deactivated"
    messages.success(request, f"Account for {student.full_name} has been {status_str}.")
    return redirect('students:student_credentials_list')


@role_required(['admin'])
@require_POST
def student_credential_bulk_create(request):
    """Bulk create credentials for unlinked students"""
    grade_id = request.POST.get('grade', '').strip()
    division_id = request.POST.get('division', '').strip()
    default_password = request.POST.get('default_password', '').strip()
    password_mode = request.POST.get('password_mode', 'default').strip()

    active_year = AcademicYear.objects.filter(is_active=True).first()

    # Query unlinked active students
    students_qs = Student.objects.filter(is_active=True, user_profile__isnull=True)

    if grade_id:
        students_qs = students_qs.filter(enrollments__grade_id=grade_id)
    if division_id:
        students_qs = students_qs.filter(enrollments__division_id=division_id)
    if active_year and (grade_id or division_id):
        students_qs = students_qs.filter(enrollments__academic_year=active_year)

    students_qs = students_qs.distinct()

    created_count = 0
    skipped_count = 0

    for student in students_qs:
        username = student.student_id.strip()
        
        if password_mode == 'random':
            pwd = generate_random_password(5)
        else:
            pwd = default_password if default_password else student.student_id.strip()

        if User.objects.filter(username=username).exists():
            skipped_count += 1
            continue

        try:
            user = User.objects.create_user(
                username=username,
                password=pwd,
                first_name=student.first_name,
                last_name=student.last_name,
                email=student.email or ''
            )
            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.role = 'student'
            profile.student_record = student
            profile.initial_password = pwd
            profile.save()
            created_count += 1
        except Exception:
            skipped_count += 1

    if created_count > 0:
        pwd_info = "with 5-character simple random passwords" if password_mode == 'random' else "with specified default password"
        messages.success(request, f"Successfully created {created_count} student user account(s) {pwd_info}!")
    if skipped_count > 0:
        messages.warning(request, f"Skipped {skipped_count} student(s) because username already exists or error occurred.")
    if created_count == 0 and skipped_count == 0:
        messages.info(request, "No unlinked students found matching your criteria.")

    return redirect('students:student_credentials_list')


@role_required(['admin'])
@require_POST
def student_credential_bulk_reset(request):
    """Bulk reset passwords to random 5-character passwords for existing accounts"""
    grade_id = request.POST.get('grade', '').strip()
    division_id = request.POST.get('division', '').strip()

    active_year = AcademicYear.objects.filter(is_active=True).first()
    students_qs = Student.objects.filter(is_active=True, user_profile__isnull=False)

    if grade_id:
        students_qs = students_qs.filter(enrollments__grade_id=grade_id)
    if division_id:
        students_qs = students_qs.filter(enrollments__division_id=division_id)
    if active_year and (grade_id or division_id):
        students_qs = students_qs.filter(enrollments__academic_year=active_year)

    students_qs = students_qs.distinct()

    reset_count = 0
    for student in students_qs:
        if hasattr(student, 'user_profile') and student.user_profile and student.user_profile.user:
            new_pwd = generate_random_password(5)
            user = student.user_profile.user
            user.set_password(new_pwd)
            user.save()
            profile = student.user_profile
            profile.initial_password = new_pwd
            profile.save()
            reset_count += 1

    messages.success(request, f"Successfully generated new 5-character random passwords for {reset_count} student accounts!")
    return redirect('students:student_credentials_list')


@role_required(['admin'])
def student_credentials_print(request):
    """Printable list of student credentials"""
    query = request.GET.get('q', '').strip()
    grade_id = request.GET.get('grade', '').strip()
    division_id = request.GET.get('division', '').strip()
    status_filter = request.GET.get('status', '').strip()

    active_year = AcademicYear.objects.filter(is_active=True).first()

    students_qs = Student.objects.filter(is_active=True).select_related(
        'user_profile', 'user_profile__user'
    ).prefetch_related('enrollments', 'enrollments__grade', 'enrollments__division').order_by('first_name')

    if query:
        students_qs = students_qs.filter(
            models.Q(student_id__icontains=query) |
            models.Q(first_name__icontains=query) |
            models.Q(last_name__icontains=query) |
            models.Q(user_profile__user__username__icontains=query)
        )

    if grade_id:
        students_qs = students_qs.filter(enrollments__grade_id=grade_id)
    if division_id:
        students_qs = students_qs.filter(enrollments__division_id=division_id)
    if active_year and (grade_id or division_id):
        students_qs = students_qs.filter(enrollments__academic_year=active_year)

    students_qs = students_qs.distinct()

    all_students_list = list(students_qs)
    def get_sort_key(s):
        enrollment = s.current_enrollment
        if enrollment and enrollment.grade:
            g_order = getattr(enrollment.grade, 'order', 999) or 999
            g_name = enrollment.grade.name
            d_name = enrollment.division.name if enrollment.division else "No Division"
            return (g_order, g_name, d_name, s.first_name, s.last_name)
        return (9999, "ZZZ", "ZZZ", s.first_name, s.last_name)

    all_students_list.sort(key=get_sort_key)

    if status_filter == 'linked':
        all_students_list = [s for s in all_students_list if hasattr(s, 'user_profile') and s.user_profile and s.user_profile.user]
    elif status_filter == 'unlinked':
        all_students_list = [s for s in all_students_list if not (hasattr(s, 'user_profile') and s.user_profile and s.user_profile.user)]
    elif status_filter == 'active':
        all_students_list = [s for s in all_students_list if hasattr(s, 'user_profile') and s.user_profile and s.user_profile.user and s.user_profile.user.is_active]
    elif status_filter == 'inactive':
        all_students_list = [s for s in all_students_list if hasattr(s, 'user_profile') and s.user_profile and s.user_profile.user and not s.user_profile.user.is_active]

    grade_obj = Grade.objects.filter(id=grade_id).first() if grade_id else None
    division_obj = Division.objects.filter(id=division_id).first() if division_id else None

    context = {
        'students': all_students_list,
        'grade': grade_obj,
        'division': division_obj,
        'query': query,
        'status_filter': status_filter,
    }
    return render(request, 'students/student_credentials_print.html', context)


@role_required(['admin'])
@require_POST
def toggle_fee_maintenance(request):
    """Toggle fee section maintenance suspension for student portal"""
    from .models import GlobalSettings
    settings = GlobalSettings.load()
    settings.suspend_student_fees = not settings.suspend_student_fees
    settings.save()
    
    status_str = "SUSPENDED FOR MAINTENANCE" if settings.suspend_student_fees else "ACTIVE (Normal Mode)"
    messages.success(request, f"Student Fee Portal status updated to: {status_str}")
    
    referer = request.META.get('HTTP_REFERER')
    if referer:
        return redirect(referer)
    return redirect('students:home')


@login_required
def student_self_profile_update(request):
    """
    Dedicated view for logged-in students to update their contact details and password.
    """
    if not hasattr(request.user, 'profile') or request.user.profile.role != 'student' or not request.user.profile.student_record:
        messages.error(request, "This page is accessible to logged-in students only.")
        return redirect('students:home')

    student = request.user.profile.student_record
    user = request.user

    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        phone = request.POST.get('phone', '').strip()
        address = request.POST.get('address', '').strip()

        # Update student contact info
        student.email = email
        student.phone = phone
        student.address = address
        student.save()

        # Update user email
        if user.email != email:
            user.email = email
            user.save()

        # Handle Password Change
        current_password = request.POST.get('current_password', '').strip()
        new_password = request.POST.get('new_password', '').strip()
        confirm_password = request.POST.get('confirm_password', '').strip()

        password_changed = False

        if current_password or new_password or confirm_password:
            if not current_password:
                messages.error(request, "Current password is required to change password.")
                return redirect('students:student_self_profile_update')

            if not user.check_password(current_password):
                messages.error(request, "Current password is incorrect.")
                return redirect('students:student_self_profile_update')

            if not new_password:
                messages.error(request, "New password cannot be empty.")
                return redirect('students:student_self_profile_update')

            if len(new_password) < 4:
                messages.error(request, "New password must be at least 4 characters long.")
                return redirect('students:student_self_profile_update')

            if new_password != confirm_password:
                messages.error(request, "New password and Confirm password do not match.")
                return redirect('students:student_self_profile_update')

            # Apply new password
            user.set_password(new_password)
            user.save()

            # Save initial_password in profile for reference
            profile = user.profile
            profile.initial_password = new_password
            profile.save()

            # Prevent logout session drop
            from django.contrib.auth import update_session_auth_hash
            update_session_auth_hash(request, user)
            password_changed = True

        if password_changed:
            messages.success(request, "Your contact details and password have been updated successfully!")
        else:
            messages.success(request, "Your contact details have been updated successfully!")

        return redirect('students:student_profile', pk=student.id)

    enrollment = student.current_enrollment

    context = {
        'student': student,
        'user': user,
        'enrollment': enrollment,
    }
    return render(request, 'students/student_self_profile_update.html', context)


def pwa_manifest(request):
    """Serve PWA manifest.json for Chrome app download/installation"""
    manifest_data = {
        "name": "Hamda International Campus",
        "short_name": "Hamda International Campus",
        "description": "Hamda International Campus ERP & Student Portal",
        "start_url": "/home/",
        "display": "standalone",
        "background_color": "#0f172a",
        "theme_color": "#4f46e5",
        "orientation": "portrait-primary",
        "scope": "/",
        "icons": [
            {
                "src": "/static/images/app_icon.png",
                "sizes": "192x192 512x512",
                "type": "image/png",
                "purpose": "any maskable"
            },
            {
                "src": "/static/images/app_icon.png",
                "sizes": "192x192 512x512",
                "type": "image/png",
                "purpose": "any"
            },
            {
                "src": "/static/img/app_icon.png",
                "sizes": "192x192",
                "type": "image/png"
            }
        ]
    }
    return JsonResponse(manifest_data, content_type='application/manifest+json')


def pwa_serviceworker(request):
    """Serve PWA service worker sw.js with root scope for Chrome PWA installation"""
    sw_code = """
const CACHE_NAME = 'hamda-campus-pwa-v6';
const urlsToCache = [
  '/static/images/app_icon.png',
  '/static/img/app_icon.png',
  '/static/img/M_LOGO.png'
];

self.addEventListener('install', event => {
  self.skipWaiting();
  event.waitUntil(
    caches.open(CACHE_NAME).then(cache => {
      return cache.addAll(urlsToCache).catch(err => console.log('PWA cache addAll err:', err));
    })
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(cacheNames => {
      return Promise.all(
        cacheNames.map(cacheName => {
          if (cacheName !== CACHE_NAME) {
            return caches.delete(cacheName);
          }
        })
      );
    }).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  // Only handle GET requests for static files to prevent blocking network/navigation/API requests
  if (event.request.method !== 'GET') return;
  const requestUrl = new URL(event.request.url);
  if (requestUrl.pathname.startsWith('/static/')) {
    event.respondWith(
      caches.match(event.request).then(cached => {
        return cached || fetch(event.request).then(response => {
          if (response && response.status === 200) {
            const responseClone = response.clone();
            caches.open(CACHE_NAME).then(cache => cache.put(event.request, responseClone));
          }
          return response;
        });
      }).catch(() => fetch(event.request))
    );
  }
});
"""
    return HttpResponse(sw_code.strip(), content_type='application/javascript')


@role_required(['admin'])
def news_ticker_list(request):
    """Admin CRUD list page for News Ticker items"""
    items = NewsTickerItem.objects.all().order_by('order', '-created_at')
    
    if request.method == 'POST':
        item_id = request.POST.get('item_id')
        title = request.POST.get('title', '').strip()
        content = request.POST.get('content', '').strip()
        icon = request.POST.get('icon', '📢').strip()
        link = request.POST.get('link', '').strip()
        text_color = request.POST.get('text_color', '#25D366').strip()
        is_active = request.POST.get('is_active') == 'on'
        try:
            order = int(request.POST.get('order', 0))
        except (ValueError, TypeError):
            order = 0
            
        if item_id:
            ticker_item = get_object_or_404(NewsTickerItem, pk=item_id)
            ticker_item.title = title
            ticker_item.content = content
            ticker_item.icon = icon
            ticker_item.link = link
            ticker_item.text_color = text_color
            ticker_item.is_active = is_active
            ticker_item.order = order
            ticker_item.save()
            messages.success(request, f"Updated ticker item '{title}' successfully.")
        else:
            NewsTickerItem.objects.create(
                title=title,
                content=content,
                icon=icon,
                link=link,
                text_color=text_color,
                is_active=is_active,
                order=order
            )
            messages.success(request, f"Added new ticker item '{title}' successfully.")
            
        return redirect('students:news_ticker_list')

    return render(request, 'students/news_ticker_list.html', {'items': items})


@role_required(['admin'])
def news_ticker_toggle(request, pk):
    """Toggle active/inactive status of a news ticker item"""
    if request.method == 'POST':
        item = get_object_or_404(NewsTickerItem, pk=pk)
        item.is_active = not item.is_active
        item.save()
        status_str = "activated" if item.is_active else "disabled"
        messages.success(request, f"Ticker item '{item.title}' is now {status_str}.")
    return redirect('students:news_ticker_list')


@role_required(['admin'])
def news_ticker_delete(request, pk):
    """Delete a news ticker item"""
    if request.method == 'POST':
        item = get_object_or_404(NewsTickerItem, pk=pk)
        title = item.title
        item.delete()
        messages.success(request, f"Deleted ticker item '{title}' successfully.")
    return redirect('students:news_ticker_list')


# ==============================================================================
# TIMETABLE MANAGEMENT SYSTEM VIEWS
# ==============================================================================

@login_required
def timetable_dashboard(request):
    """Main dashboard for Timetable management system"""
    grades = Grade.objects.all()
    divisions = Division.objects.all()
    teachers_count = User.objects.filter(profile__role='teacher').count()
    slots_count = TimetableSlot.objects.count()
    assignments_count = TeacherSubjectAssignment.objects.count()
    period_timings_count = PeriodTiming.objects.count()

    context = {
        'grades': grades,
        'divisions': divisions,
        'teachers_count': teachers_count,
        'slots_count': slots_count,
        'assignments_count': assignments_count,
        'period_timings_count': period_timings_count,
    }
    return render(request, 'students/timetable_dashboard.html', context)


@role_required(['admin'])
def period_timing_list(request):
    """CRUD list view for Period Timings"""
    if request.method == 'POST':
        period_id = request.POST.get('period_id')
        name = request.POST.get('name', '').strip()
        start_time = request.POST.get('start_time')
        end_time = request.POST.get('end_time')
        period_order = request.POST.get('period_order', 1)
        is_break = request.POST.get('is_break') == 'on'

        if name and start_time and end_time:
            if period_id:
                pt = get_object_or_404(PeriodTiming, pk=period_id)
                pt.name = name
                pt.start_time = start_time
                pt.end_time = end_time
                pt.period_order = period_order
                pt.is_break = is_break
                pt.save()
                messages.success(request, f"Updated Period Timing '{name}'.")
            else:
                PeriodTiming.objects.create(
                    name=name,
                    start_time=start_time,
                    end_time=end_time,
                    period_order=period_order,
                    is_break=is_break
                )
                messages.success(request, f"Created Period Timing '{name}'.")
            return redirect('students:period_timing_list')

    timings = PeriodTiming.objects.all()
    return render(request, 'students/period_timing_list.html', {'timings': timings})


@role_required(['admin'])
def period_timing_seed(request):
    """Seed standard 8-period school timings if none exist"""
    if request.method == 'POST':
        if PeriodTiming.objects.exists():
            messages.warning(request, "Period timings already exist. Delete them first if you want to re-seed defaults.")
            return redirect('students:period_timing_list')

        defaults = [
            {'name': 'Period 1', 'start_time': '08:30', 'end_time': '09:15', 'period_order': 1, 'is_break': False},
            {'name': 'Period 2', 'start_time': '09:15', 'end_time': '10:00', 'period_order': 2, 'is_break': False},
            {'name': 'Tea Break', 'start_time': '10:00', 'end_time': '10:15', 'period_order': 3, 'is_break': True},
            {'name': 'Period 3', 'start_time': '10:15', 'end_time': '11:00', 'period_order': 4, 'is_break': False},
            {'name': 'Period 4', 'start_time': '11:00', 'end_time': '11:45', 'period_order': 5, 'is_break': False},
            {'name': 'Lunch Break', 'start_time': '11:45', 'end_time': '12:30', 'period_order': 6, 'is_break': True},
            {'name': 'Period 5', 'start_time': '12:30', 'end_time': '13:15', 'period_order': 7, 'is_break': False},
            {'name': 'Period 6', 'start_time': '13:15', 'end_time': '14:00', 'period_order': 8, 'is_break': False},
        ]
        for d in defaults:
            PeriodTiming.objects.create(**d)
        messages.success(request, "Successfully created default period timings!")
    return redirect('students:period_timing_list')


@role_required(['admin'])
def period_timing_delete(request, pk):
    if request.method == 'POST':
        pt = get_object_or_404(PeriodTiming, pk=pk)
        name = pt.name
        pt.delete()
        messages.success(request, f"Deleted period timing '{name}'.")
    return redirect('students:period_timing_list')


@role_required(['admin', 'teacher'])
def teacher_assignment_list(request):
    """View to assign teachers to subjects for Grade and Division"""
    if request.method == 'POST':
        teacher_id = request.POST.get('teacher_id')
        subject_id = request.POST.get('subject_id')
        grade_id = request.POST.get('grade_id')
        division_id = request.POST.get('division_id')
        periods_per_week = request.POST.get('periods_per_week', 5)

        teacher = get_object_or_404(User, pk=teacher_id)
        subject = get_object_or_404(Subject, pk=subject_id)
        grade = get_object_or_404(Grade, pk=grade_id)
        division = Division.objects.filter(pk=division_id).first() if division_id else None

        active_year = AcademicYear.objects.filter(is_active=True).first() or AcademicYear.objects.order_by('-start_date').first()

        TeacherSubjectAssignment.objects.update_or_create(
            teacher=teacher,
            subject=subject,
            grade=grade,
            division=division,
            defaults={
                'periods_per_week': int(periods_per_week),
                'academic_year': active_year,
            }
        )
        messages.success(request, f"Assigned {teacher.get_full_name() or teacher.username} to {subject.name} ({grade.name} {division.name if division else ''}).")
        return redirect('students:teacher_assignment_list')

    assignments = TeacherSubjectAssignment.objects.select_related('teacher', 'subject', 'grade', 'division').all()
    teachers = User.objects.filter(profile__role='teacher').order_by('first_name', 'last_name', 'username')
    grades = Grade.objects.all()
    divisions = Division.objects.select_related('grade').all()
    subjects = Subject.objects.filter(is_active=True).select_related('grade', 'division')

    context = {
        'assignments': assignments,
        'teachers': teachers,
        'grades': grades,
        'divisions': divisions,
        'subjects': subjects,
    }
    return render(request, 'students/teacher_assignment_list.html', context)


@role_required(['admin'])
def teacher_assignment_delete(request, pk):
    if request.method == 'POST':
        assignment = get_object_or_404(TeacherSubjectAssignment, pk=pk)
        assignment.delete()
        messages.success(request, "Deleted teacher subject assignment.")
    return redirect('students:teacher_assignment_list')


@role_required(['admin', 'teacher'])
def timetable_builder(request):
    """Interactive Weekly Timetable Grid Builder for a selected Grade and Division"""
    grades = Grade.objects.all()

    grade_id = request.GET.get('grade_id')
    division_id = request.GET.get('division_id')

    selected_grade = Grade.objects.filter(pk=grade_id).first() if grade_id else grades.first()
    divisions = Division.objects.filter(grade=selected_grade) if selected_grade else Division.objects.none()
    selected_division = divisions.filter(pk=division_id).first() if division_id else None

    period_timings = PeriodTiming.objects.all().order_by('period_order')
    days_of_week = [
        ('monday', 'Monday'),
        ('tuesday', 'Tuesday'),
        ('wednesday', 'Wednesday'),
        ('thursday', 'Thursday'),
        ('friday', 'Friday'),
        ('saturday', 'Saturday'),
    ]

    active_year = AcademicYear.objects.filter(is_active=True).first() or AcademicYear.objects.order_by('-start_date').first()

    # Get assigned subjects and teachers for this class
    class_assignments = []
    if selected_grade:
        class_assignments = TeacherSubjectAssignment.objects.filter(
            grade=selected_grade
        ).select_related('teacher', 'subject', 'division')
        if selected_division:
            class_assignments = class_assignments.filter(
                Q(division=selected_division) | Q(division__isnull=True)
            )

    all_teachers = User.objects.filter(profile__role='teacher').order_by('first_name', 'last_name')
    all_subjects = Subject.objects.filter(is_active=True)
    if selected_grade:
        all_subjects = all_subjects.filter(grade=selected_grade)
        if selected_division:
            all_subjects = all_subjects.filter(
                Q(division=selected_division) | Q(division__isnull=True)
            )

    # Fetch existing slots for grid
    slots_map = {}
    if selected_grade:
        slots_qs = TimetableSlot.objects.filter(grade=selected_grade)
        if selected_division:
            slots_qs = slots_qs.filter(
                Q(division=selected_division) | Q(division__isnull=True)
            ).order_by('division__id')
        else:
            slots_qs = slots_qs.filter(division__isnull=True)
        existing_slots = slots_qs.select_related('subject', 'teacher', 'period_timing', 'division')

        for slot in existing_slots:
            key = f"{slot.day_of_week}_{slot.period_timing_id}"
            if key not in slots_map or slot.division_id == (selected_division.id if selected_division else None):
                slots_map[key] = slot
                slots_map[str(key)] = slot

    all_divisions = divisions

    context = {
        'grades': grades,
        'divisions': divisions,
        'all_divisions': all_divisions,
        'selected_grade': selected_grade,
        'selected_division': selected_division,
        'period_timings': period_timings,
        'days_of_week': days_of_week,
        'class_assignments': class_assignments,
        'all_teachers': all_teachers,
        'all_subjects': all_subjects,
        'slots_map': slots_map,
        'active_year': active_year,
    }
    return render(request, 'students/timetable_builder.html', context)


@role_required(['admin', 'teacher'])
def timetable_check_clash_ajax(request):
    """AJAX endpoint to check if assigning a teacher to a day and period causes a clash"""
    if request.method == 'POST':
        grade_id = request.POST.get('grade_id')
        division_id = request.POST.get('division_id')
        day_of_week = request.POST.get('day_of_week')
        period_timing_id = request.POST.get('period_timing_id')
        teacher_id = request.POST.get('teacher_id')
        subject_id = request.POST.get('subject_id')
        slot_id = request.POST.get('slot_id')
        is_combined = request.POST.get('is_combined') == 'true'

        if not (day_of_week and period_timing_id and teacher_id):
            return JsonResponse({'has_clash': False})

        teacher = User.objects.filter(pk=teacher_id).first()
        period_timing = PeriodTiming.objects.filter(pk=period_timing_id).first()
        if not (teacher and period_timing):
            return JsonResponse({'has_clash': False})

        # Check teacher clash (teacher already assigned to another class at this time)
        query = TimetableSlot.objects.filter(
            teacher=teacher,
            day_of_week=day_of_week,
            period_timing=period_timing
        )
        if slot_id:
            query = query.exclude(pk=slot_id)

        clash = query.first()
        if clash:
            # If user marked is_combined and existing clash is ALSO combined with matching subject name, allow joint hall class!
            selected_subject = Subject.objects.filter(pk=subject_id).first() if subject_id else None
            is_valid_combined = (
                is_combined and clash.is_combined and selected_subject and 
                (selected_subject.name.strip().lower() == clash.subject.name.strip().lower() or selected_subject.is_common_subject)
            )
            if not is_valid_combined:
                div_str = f" {clash.division.name}" if clash.division else ""
                msg = f"⚠️ Conflict: {teacher.get_full_name() or teacher.username} is already teaching {clash.grade.name}{div_str} ({clash.subject.name}) in {period_timing.name} on {clash.get_day_of_week_display()}!"
                return JsonResponse({
                    'has_clash': True,
                    'clash_type': 'teacher',
                    'message': msg,
                    'clash_class': f"{clash.grade.name}{div_str}",
                    'clash_subject': clash.subject.name,
                })

        return JsonResponse({'has_clash': False})

    return JsonResponse({'error': 'Invalid request'}, status=400)


@role_required(['admin', 'teacher'])
def timetable_save_slot_ajax(request):
    """AJAX endpoint to save, update, or remove a timetable slot with combined class support"""
    import uuid
    if request.method == 'POST':
        grade_id = request.POST.get('grade_id')
        division_id = request.POST.get('division_id')
        day_of_week = request.POST.get('day_of_week')
        period_timing_id = request.POST.get('period_timing_id')
        subject_id = request.POST.get('subject_id')
        teacher_id = request.POST.get('teacher_id')
        room_number = request.POST.get('room_number', '').strip()
        is_combined = request.POST.get('is_combined') == 'true'
        joint_division_ids = request.POST.getlist('joint_division_ids[]') or request.POST.getlist('joint_division_ids')

        grade = get_object_or_404(Grade, pk=grade_id)
        division = Division.objects.filter(pk=division_id).first() if division_id else None
        period_timing = get_object_or_404(PeriodTiming, pk=period_timing_id)
        active_year = AcademicYear.objects.filter(is_active=True).first() or AcademicYear.objects.order_by('-start_date').first()

        existing_slot = TimetableSlot.objects.filter(
            grade=grade,
            division=division,
            day_of_week=day_of_week,
            period_timing=period_timing
        ).first()

        group_id = (existing_slot.combined_group_id if (existing_slot and existing_slot.combined_group_id) 
                    else str(uuid.uuid4())[:8])

        # If subject or teacher is cleared, delete the slot
        if not subject_id or not teacher_id:
            if existing_slot and existing_slot.is_combined and existing_slot.combined_group_id:
                TimetableSlot.objects.filter(combined_group_id=existing_slot.combined_group_id).delete()
            else:
                TimetableSlot.objects.filter(
                    grade=grade,
                    division=division,
                    day_of_week=day_of_week,
                    period_timing=period_timing
                ).delete()
            return JsonResponse({'status': 'success', 'action': 'deleted'})

        subject = get_object_or_404(Subject, pk=subject_id)
        teacher = get_object_or_404(User, pk=teacher_id)

        try:
            # 1. Save primary slot
            slot, created = TimetableSlot.objects.update_or_create(
                grade=grade,
                division=division,
                day_of_week=day_of_week,
                period_timing=period_timing,
                defaults={
                    'subject': subject,
                    'teacher': teacher,
                    'room_number': room_number,
                    'academic_year': active_year,
                    'is_combined': is_combined,
                    'combined_group_id': group_id if is_combined else None,
                }
            )

            # 2. If is_combined and joint_division_ids provided, create/update slots for joined divisions!
            if is_combined and joint_division_ids:
                for j_div_id in joint_division_ids:
                    j_div = Division.objects.filter(pk=j_div_id).first()
                    if j_div and (j_div != division or grade != grade):
                        # Find matching subject for that joined class or fallback to current subject
                        j_subject = Subject.objects.filter(
                            grade=grade, division=j_div, name__iexact=subject.name
                        ).first() or subject

                        TimetableSlot.objects.update_or_create(
                            grade=grade,
                            division=j_div,
                            day_of_week=day_of_week,
                            period_timing=period_timing,
                            defaults={
                                'subject': j_subject,
                                'teacher': teacher,
                                'room_number': room_number,
                                'academic_year': active_year,
                                'is_combined': True,
                                'combined_group_id': group_id,
                            }
                        )

            return JsonResponse({
                'status': 'success',
                'action': 'created' if created else 'updated',
                'slot_id': slot.id,
                'subject_name': subject.name,
                'teacher_name': teacher.get_full_name() or teacher.username,
                'room_number': room_number,
                'is_combined': is_combined,
            })
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)

    return JsonResponse({'error': 'Invalid request'}, status=400)


@login_required
def teacher_my_schedule(request):
    """View for logged-in teacher or admin to inspect each teacher's weekly teaching schedule"""
    is_admin = (
        getattr(getattr(request.user, 'profile', None), 'role', None) in ['admin', 'superadmin'] 
        or request.user.is_superuser 
        or request.user.is_staff
    )

    # Get all teachers (users with teacher role, or who have timetable slots/assignments)
    all_teachers_qs = User.objects.filter(
        Q(profile__role='teacher') | Q(timetable_slots__isnull=False) | Q(subject_assignments__isnull=False)
    ).distinct().order_by('first_name', 'last_name', 'username')
    
    if not all_teachers_qs.exists():
        all_teachers_qs = User.objects.filter(is_active=True).order_by('first_name', 'last_name', 'username')

    # Precalculate total allocated slots per teacher for quick admin display
    slot_counts = dict(
        TimetableSlot.objects.values('teacher_id').annotate(count=Count('id')).values_list('teacher_id', 'count')
    )

    all_teachers = []
    for t in all_teachers_qs:
        t.total_allocated_slots = slot_counts.get(t.id, 0)
        all_teachers.append(t)

    teacher_id = request.GET.get('teacher_id')
    if is_admin:
        if teacher_id:
            teacher = get_object_or_404(User, pk=teacher_id)
        else:
            # Default to the first available teacher for admin, fallback to current user
            teacher = all_teachers_qs.first() or request.user
    else:
        teacher = request.user

    period_timings = PeriodTiming.objects.all().order_by('period_order')
    days_of_week = [
        ('monday', 'Monday'),
        ('tuesday', 'Tuesday'),
        ('wednesday', 'Wednesday'),
        ('thursday', 'Thursday'),
        ('friday', 'Friday'),
        ('saturday', 'Saturday'),
    ]

    slots = TimetableSlot.objects.filter(teacher=teacher).select_related('grade', 'division', 'subject', 'period_timing')

    schedule_map = {}
    for slot in slots:
        key = f"{slot.day_of_week}_{slot.period_timing_id}"
        schedule_map[key] = slot

    context = {
        'teacher': teacher,
        'is_admin': is_admin,
        'period_timings': period_timings,
        'days_of_week': days_of_week,
        'schedule_map': schedule_map,
        'slots_map': schedule_map,
        'all_teachers': all_teachers,
        'total_periods': slots.count(),
    }
    return render(request, 'students/teacher_my_schedule.html', context)


@login_required
def class_timetable_view(request, grade_id=None):
    """Public / Printable View of Class Timetable for students, parents, and teachers.
    Supports viewing/printing all classes on the noticeboard or filtering to a specific class/division.
    """
    grades = Grade.objects.prefetch_related('divisions').all()
    
    param_grade_id = request.GET.get('grade_id') or (str(grade_id) if grade_id else None)
    division_id = request.GET.get('division_id')
    
    show_all = False
    selected_grade = None
    selected_division = None
    divisions = Division.objects.none()

    if not param_grade_id or param_grade_id == 'all':
        show_all = True
    else:
        try:
            selected_grade = Grade.objects.filter(pk=int(param_grade_id)).first()
        except (ValueError, TypeError):
            selected_grade = None
            
        if selected_grade:
            divisions = selected_grade.divisions.all()
            if division_id:
                try:
                    selected_division = divisions.filter(pk=int(division_id)).first()
                except (ValueError, TypeError):
                    selected_division = None
        else:
            show_all = True

    period_timings = PeriodTiming.objects.all().order_by('period_order')
    days_of_week = [
        ('monday', 'Monday'),
        ('tuesday', 'Tuesday'),
        ('wednesday', 'Wednesday'),
        ('thursday', 'Thursday'),
        ('friday', 'Friday'),
        ('saturday', 'Saturday'),
    ]

    # Pre-fetch timetable slots
    if show_all:
        all_slots = TimetableSlot.objects.all().select_related('subject', 'teacher', 'period_timing', 'division', 'grade')
    else:
        slots_qs = TimetableSlot.objects.filter(grade=selected_grade)
        if selected_division:
            slots_qs = slots_qs.filter(Q(division=selected_division) | Q(division__isnull=True))
        else:
            slots_qs = slots_qs.filter(division__isnull=True)
        all_slots = slots_qs.select_related('subject', 'teacher', 'period_timing', 'division', 'grade')

    # Index slots by (grade_id, division_id) and grade common slots
    slots_by_key = {}
    common_slots_by_grade = {}
    for slot in all_slots:
        g_id = slot.grade_id
        d_id = slot.division_id
        if d_id is None:
            common_slots_by_grade.setdefault(g_id, []).append(slot)
        slots_by_key.setdefault((g_id, d_id), []).append(slot)

    def build_slots_map(g_id, d_id):
        s_map = {}
        for s in common_slots_by_grade.get(g_id, []):
            k = f"{s.day_of_week}_{s.period_timing_id}"
            s_map[k] = s
        if d_id is not None:
            for s in slots_by_key.get((g_id, d_id), []):
                k = f"{s.day_of_week}_{s.period_timing_id}"
                s_map[k] = s
        return s_map

    class_timetables = []
    if show_all:
        for g in grades:
            divs = list(g.divisions.all())
            if divs:
                for d in divs:
                    class_timetables.append({
                        'grade': g,
                        'division': d,
                        'title': f"{g.name} - Division {d.name}",
                        'subtitle': f"Class: {g.name} &bull; Section {d.name}",
                        'slots_map': build_slots_map(g.id, d.id),
                    })
            else:
                class_timetables.append({
                    'grade': g,
                    'division': None,
                    'title': g.name,
                    'subtitle': f"Class: {g.name}",
                    'slots_map': build_slots_map(g.id, None),
                })
    else:
        if selected_grade:
            if selected_division:
                title = f"{selected_grade.name} - Division {selected_division.name}"
                subtitle = f"Class: {selected_grade.name} &bull; Section {selected_division.name}"
                s_map = build_slots_map(selected_grade.id, selected_division.id)
            else:
                title = selected_grade.name
                subtitle = f"Class: {selected_grade.name} (General / Fixed Slots)"
                s_map = build_slots_map(selected_grade.id, None)
            
            class_timetables.append({
                'grade': selected_grade,
                'division': selected_division,
                'title': title,
                'subtitle': subtitle,
                'slots_map': s_map,
            })

    context = {
        'grades': grades,
        'divisions': divisions,
        'selected_grade': selected_grade,
        'selected_division': selected_division,
        'show_all': show_all,
        'class_timetables': class_timetables,
        'period_timings': period_timings,
        'days_of_week': days_of_week,
    }
    return render(request, 'students/class_timetable_view.html', context)


@role_required(['admin', 'teacher'])
def substitute_teacher_finder_ajax(request):
    """Finds all free teachers available during a specific day and period timing"""
    day_of_week = request.GET.get('day_of_week')
    period_timing_id = request.GET.get('period_timing_id')

    if not day_of_week or not period_timing_id:
        return JsonResponse({'free_teachers': []})

    # Get IDs of teachers who are currently teaching a class in this period
    busy_teacher_ids = TimetableSlot.objects.filter(
        day_of_week=day_of_week,
        period_timing_id=period_timing_id
    ).values_list('teacher_id', flat=True)

    # Get free teachers
    free_teachers = User.objects.filter(profile__role='teacher').exclude(id__in=busy_teacher_ids)

    results = []
    for t in free_teachers:
        name = t.get_full_name() or t.username
        results.append({'id': t.id, 'name': name})

    return JsonResponse({'free_teachers': results, 'count': len(results)})










