"""
make_report.py - builds EMP_Project_Report.pdf  (A4, 10pt body, as the template asks).

HOW TO USE: fill in the CONFIG block below, then run:
    pip install reportlab
    python make_report.py
Anything left empty shows up as a YELLOW [placeholder] in the PDF, so you can't miss it.
"""
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
                                Flowable, KeepTogether)

# =========================== CONFIG: EDIT THIS ===========================
NAME = "SYED AFEEZU RAHEMAN A"            # e.g. "Your Full Name"
ROLL = "24f2001796"            # e.g. "21f1000000"
EMAIL = "24f2001796@ds.study.iitm.ac.in"           # student email
ABOUT = (" I'm a Dual degree student of the IIT Madras BS degree programme and Jerusalem College of Engineering with a background in AI/ML."
         "This is my first full-stack web application.")
VIDEO_LINK = ""      # Drive link, access = anyone with the link
# Be HONEST here. Describe what you really did.
AI_DECLARATION = (
    "<b>Extent of AI/LLM use: high.</b> Due to my end semester exam ,I had to use Claude (Anthropic) to plan the architecture, generate most of "
    "the Flask code (models, routes, business rules, Jinja2 templates) and Reviewed them myself. An AI "
    "coding agent (Antigravity) was used to write the pytest suite and fix bugs (logged in "
    "CHANGES.md). I ran and tested every feature manually, studied the code file by file, and can explain and "
    "modify it. The project statement analysis, final verification and the demo are my own."
)
OUTPUT = "EMP_Project_Report.pdf"
# =========================================================================

BLUE = colors.HexColor("#000000")
PH = '<font backColor="#fff176">[%s]</font>'


def val(v, label):
    return v if v.strip() else PH % label


body = ParagraphStyle("body", fontName="Helvetica", fontSize=10, leading=11.8, spaceAfter=2)
small = ParagraphStyle("small", parent=body, fontSize=8, leading=9.4, spaceAfter=0)
bullet = ParagraphStyle("bullet", parent=body, leftIndent=10, bulletIndent=1, spaceAfter=0.5)
h = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=11, leading=13, textColor=BLUE,
                   spaceBefore=6, spaceAfter=2,underlineWidth=0.5, underlineOffset=-1.5, underlineGap=0.5)
title = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=BLUE, spaceAfter=0)
sub = ParagraphStyle("sub", parent=body, textColor=colors.black, fontSize=9, spaceAfter=3)


def H(text):
    return Paragraph(text, h)


def B(text):
    return Paragraph(text, bullet, bulletText="-")


# ------------------------------------------------------------ ER diagram
BOXES = {   # name: (col, row, [lines])
    "course": (0, 0, ["PK id", "code (UQ), name", "description", "status: active/inactive"]),
    "exam": (1, 0, ["PK id, FK course_id", "name, exam_type", "duration_minutes, max_marks",
                    "4 timeline dates (create/book)", "status, results_published"]),
    "rubric": (2, 0, ["PK id, FK exam_id", "criterion", "max_marks, weightage", "description"]),
    "rubric_score": (3, 0, ["PK id", "FK evaluation_id", "FK rubric_id", "marks"]),
    "slot": (1, 1, ["PK id, FK exam_id", "FK examiner_id (user)", "date, start_time, end_time",
                    "capacity, available_seats", "status"]),
    "booking": (2, 1, ["PK id", "FK student_id (user)", "FK slot_id, FK exam_id", "booked_at, status"]),
    "evaluation": (3, 1, ["PK id", "FK booking_id (UQ)", "FK examiner_id (user)", "total_marks, remarks"]),
    "exam_examiners": (0, 2, ["PK,FK exam_id", "PK,FK examiner_id (user)", "(link table: many-to-many)"]),
    "user": (2, 2, ["PK id", "name, email (UQ), password_hash", "role: admin/examiner/student",
                    "status: active/pending/deactivated"]),
    "examiner_profile": (3, 2, ["PK id", "FK user_id (UQ)", "department, contact"]),
    "student_profile": (2, 3, ["PK id", "FK user_id (UQ)", "roll_no (UQ), contact"]),
}
EDGES = [  # (A, B, end-label at A, end-label at B)
    ("course", "exam", "1", "N"), ("exam", "rubric", "1", "N"), ("exam", "exam_examiners", "1", "N"),
    ("exam_examiners", "user", "N", "1"), ("exam", "slot", "1", "N"), ("exam", "booking", "1", "N"),
    ("user", "slot", "1", "N"), ("user", "booking", "1", "N"), ("slot", "booking", "1", "N"),
    ("booking", "evaluation", "1", "1"), ("user", "evaluation", "1", "N"),
    ("evaluation", "rubric_score", "1", "N"), ("rubric", "rubric_score", "1", "N"),
    ("user", "examiner_profile", "1", "1"), ("user", "student_profile", "1", "1"),
]


class ERDiagram(Flowable):
    BW, BH, RP = 118.0, 52.0, 72.0

    def __init__(self, width):
        super().__init__()
        self.width = width
        self.height = 3 * self.RP + self.BH
        self.px = (width - self.BW) / 3

    def center(self, name):
        col, row, _ = BOXES[name]
        return (col * self.px + self.BW / 2, self.height - row * self.RP - self.BH / 2)

    def edge_point(self, name, other):
        """Where the line from this box's centre towards `other` leaves the box border."""
        (cx, cy), (ox, oy) = self.center(name), self.center(other)
        dx, dy = ox - cx, oy - cy
        ts = []
        if dx:
            ts.append((self.BW / 2) / abs(dx))
        if dy:
            ts.append((self.BH / 2) / abs(dy))
        t = min(ts)
        return cx + dx * t, cy + dy * t

    def draw(self):
        c = self.canv
        c.setStrokeColor(colors.HexColor("#666666"))
        c.setLineWidth(0.7)
        for a, b, la, lb in EDGES:
            pa, pb = self.edge_point(a, b), self.edge_point(b, a)
            c.line(pa[0], pa[1], pb[0], pb[1])
            for (p, q, lab) in ((pa, pb, la), (pb, pa, lb)):
                dx, dy = q[0] - p[0], q[1] - p[1]
                n = (dx * dx + dy * dy) ** 0.5 or 1
                ux, uy = dx / n, dy / n
                c.setFont("Helvetica-Bold", 7)
                c.setFillColor(colors.HexColor("#b00020"))
                c.drawString(p[0] + ux * 6 - uy * 5 - 2, p[1] + uy * 6 + ux * 5 - 2, lab)
        for name, (col, row, lines) in BOXES.items():
            x, y = col * self.px, self.height - row * self.RP - self.BH
            c.setFillColor(colors.white)
            c.setStrokeColor(BLUE)
            c.setLineWidth(0.9)
            c.rect(x, y, self.BW, self.BH, fill=1, stroke=1)
            c.setFillColor(BLUE)
            c.rect(x, y + self.BH - 10.5, self.BW, 10.5, fill=1, stroke=0)
            c.setFillColor(colors.white)
            c.setFont("Helvetica-Bold", 7.2)
            c.drawString(x + 3, y + self.BH - 8, name)
            c.setFillColor(colors.black)
            c.setFont("Helvetica", 6.1)
            for i, line in enumerate(lines):
                c.drawString(x + 3, y + self.BH - 18 - i * 6.9, line)
        c.setFillColor(colors.HexColor("#333333"))
        c.setFont("Helvetica", 6.6)
        ly = self.height - 3 * self.RP - 8
        for i, t in enumerate(["PK = primary key, FK = foreign key, UQ = unique.",
                               "1 / N = the 'one' / 'many' end of a relationship.",
                               "'user' stores all three roles (admin, examiner, student)."]):
            c.drawString(0, ly - i * 9, t)


# ------------------------------------------------------------ schema table
SCHEMA = [
    ("user", "id PK; name; email UNIQUE NOT NULL; password_hash (hashed); role (admin/examiner/student); "
             "status (active/pending/deactivated); created_at"),
    ("examiner_profile", "id PK; user_id FK-user UNIQUE; department; contact"),
    ("student_profile", "id PK; user_id FK-user UNIQUE; roll_no UNIQUE; contact"),
    ("course", "id PK; code UNIQUE NOT NULL; name NOT NULL; description; status (active/inactive)"),
    ("exam", "id PK; course_id FK; name; exam_type (Viva/Practical/Project Demo/Assessment); duration_minutes; "
             "max_marks; slot_creation_start/end; booking_start/end; status (Draft/Slot Creation/Booking Open/"
             "Closed/Completed); results_published"),
    ("exam_examiners", "exam_id FK + examiner_id FK-user (composite primary key): examiners assigned to an exam"),
    ("rubric", "id PK; exam_id FK (delete cascades); criterion; max_marks; weightage; description"),
    ("slot", "id PK; exam_id FK; examiner_id FK-user; date; start_time; end_time; capacity; available_seats; "
             "status (Available/Full/Cancelled/Completed)"),
    ("booking", "id PK; student_id FK-user; slot_id FK; exam_id FK; booked_at; status (Booked/Cancelled/Completed)"),
    ("evaluation", "id PK; booking_id FK UNIQUE; examiner_id FK-user; total_marks; remarks; evaluated_at"),
    ("rubric_score", "id PK; evaluation_id FK (delete cascades); rubric_id FK; marks"),
]


def schema_table(width):
    rows = [[Paragraph("<b>Table</b>", small), Paragraph("<b>Columns and constraints</b>", small)]]
    for t, d in SCHEMA:
        rows.append([Paragraph("<b>%s</b>" % t, small), Paragraph(d, small)])
    tb = Table(rows, colWidths=[78, width - 78])
    tb.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dde6f2")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]))
    return tb


# ------------------------------------------------------------ page + story
def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.grey)
    canvas.drawString(1.5 * cm, 0.9 * cm, "Examination Management Portal - Project Report")
    canvas.drawRightString(A4[0] - 1.5 * cm, 0.9 * cm, "Page %d" % doc.page)
    canvas.restoreState()


def build():
    doc = SimpleDocTemplate(OUTPUT, pagesize=A4, leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                            topMargin=1.3 * cm, bottomMargin=1.5 * cm,
                            title="EMP Project Report", author=NAME or "Student")
    W = A4[0] - 3 * cm
    s = []
    s += [Paragraph("Examination Management Portal (EMP)", title),
          Paragraph("Project report - Application Development 1 (Sep 2026 term)", sub)]

    s += [H("Author"),
          Paragraph("<b>Name:</b> %s &nbsp;&nbsp; <b>Roll number:</b> %s &nbsp;&nbsp; <b>Email:</b> %s"
                    % (val(NAME, "your full name"), val(ROLL, "roll number"), val(EMAIL, "student email")), body),
          Paragraph(ABOUT, body)]

    s += [H("Description"),
          Paragraph("A role-based web portal for managing examinations. The <b>Admin</b> configures courses, "
                    "examinations, rubrics and timelines and manages examiners; <b>Examiners</b> create slots and "
                    "evaluate students with rubrics; <b>Students</b> book slots, track bookings and see published "
                    "results. Rules such as booking windows, slot capacity and ownership are enforced on the server.",
                    body)]

    s += [H("Technologies used"),
          B("<b>Flask</b> - back-end and routing; the code is split into blueprints (auth, admin, examiner, student)."),
          B("<b>Jinja2 + HTML + Bootstrap 5</b> (local static file) - server-rendered, responsive UI. No JavaScript "
            "is used for any core feature (only browser confirm() pop-ups on delete buttons)."),
          B("<b>SQLite via Flask-SQLAlchemy</b> - tables are Python classes and are created in code with "
            "db.create_all(); the Admin account is seeded programmatically."),
          B("<b>Flask-Login</b> - sessions and current_user; a custom <i>role_required</i> decorator adds "
            "role-based access control. <b>Werkzeug</b> - password hashing. <b>pytest</b> (dev only) - tests.")]

    s += [H("DB schema design"), schema_table(W), Spacer(1, 4),
          Paragraph("<b>Why it is designed this way:</b>", body),
          B("One <i>user</i> table with a role column gives a single login path; role-specific details sit in "
            "one-to-one profile tables (UNIQUE user_id)."),
          B("<i>slot.available_seats</i> is stored next to capacity so a seat can be taken with one atomic "
            "UPDATE ... WHERE available_seats &gt; 0, which makes overbooking impossible."),
          B("<i>booking.exam_id</i> is stored directly so the 'one booking per exam' check is a single query."),
          B("Slots and bookings are never deleted, only marked Cancelled/Completed, so full history is kept. "
            "<i>evaluation</i> is one-to-one with booking; per-criterion marks live in <i>rubric_score</i>."),
          Spacer(1, 3),
          KeepTogether([Paragraph("<b>ER diagram</b>", body), ERDiagram(W)])]

    s += [H("API design"),
          Paragraph("No REST/JSON API was built (the project statement lists it as optional), so there is no YAML "
                    "file. All features are server-rendered Flask routes: <i>/login, /register/&lt;role&gt;</i>; "
                    "<i>/admin/...</i> (courses, exams, rubrics, examiners, slots, bookings, reschedule, search, "
                    "publish); <i>/examiner/...</i> (slots, evaluate); <i>/student/...</i> (exams, book, cancel, "
                    "bookings, results, profile).", body)]

    s += [H("Architecture and features"),
          Paragraph("<b>Organisation:</b> <i>app.py</i> creates the app, registers blueprints and initialises the "
                    "database; <i>models.py</i> holds all tables; the controllers are <i>auth.py, admin.py, "
                    "examiner.py, student.py</i>; <i>decorators.py</i> has the role check; <i>rules.py</i> holds the "
                    "business rules (windows, capacity, duplicates, reschedule) so routes stay thin; "
                    "<i>templates/</i> has base.html plus admin/, examiner/ and student/ folders; <i>static/</i> "
                    "has Bootstrap; <i>seed_demo.py</i> loads demo data.", body),
          Paragraph("<b>Core features:</b> role-based registration and login (examiners need Admin approval); "
                    "Admin CRUD for courses, exams and rubrics, examiner approval, open/close of slot creation and "
                    "booking, dashboard totals, search by name or ID, view of all slots and bookings, rescheduling "
                    "and examiner change; examiners create/edit/remove slots only inside the allowed periods, view "
                    "booked students and evaluate them per rubric criterion with remarks; students search and "
                    "filter exams, book and cancel (before the deadline), see history and published results, and "
                    "edit their profile. The rules (windows, no overbooking, auto-closing full slots, no duplicate "
                    "booking, own-slot evaluation only) are enforced on the server in <i>rules.py</i> and "
                    "<i>examiner.py</i>.", body),
          Paragraph("<b>Additional features:</b> clash detection for students and examiners, results "
                    "publish/unpublish control, rubric lock after Draft, guarded deletes, offline Bootstrap, demo "
                    "seed script and an automated pytest suite.", body)]

    s += [H("AI / LLM declaration"), Paragraph(AI_DECLARATION, body)]
    s += [H("Video"), Paragraph("Presentation video: %s" % val(VIDEO_LINK, "paste Drive link here"), body)]

    doc.build(s, onFirstPage=footer, onLaterPages=footer)


if __name__ == "__main__":
    build()
    print("Wrote", OUTPUT)