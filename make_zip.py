"""
make_zip.py - builds a clean submission zip and sanity-checks it.

USAGE (copy this file INTO your project folder, the one with app.py, then run there):
    python make_zip.py path/to/your_final_report.pdf

Result: ../24f2001796_submission.zip containing
    your_final_report.pdf
    emp/            (your code, WITHOUT venv, __pycache__, instance/emp.db, .git ...)
"""
import sys
import zipfile
from pathlib import Path

ROLL = "24f2001796"
CODE_FOLDER_NAME = "emp"
SKIP_DIRS = {"venv", ".venv", "env", "__pycache__", ".git", ".pytest_cache", "instance",
             ".idea", ".vscode", "node_modules"}
SKIP_FILES = {".DS_Store", "make_zip.py"}
SKIP_SUFFIXES = {".pyc", ".db", ".sqlite", ".sqlite3", ".zip"}
REQUIRED = ["app.py", "models.py", "requirements.txt", "README.md", "templates/base.html",
            "static/bootstrap.min.css"]
RECOMMENDED = ["CHANGES.md", "tests"]

if len(sys.argv) != 2 or not sys.argv[1].lower().endswith(".pdf"):
    sys.exit("Usage: python make_zip.py path/to/your_final_report.pdf")
report = Path(sys.argv[1])
root = Path(__file__).resolve().parent if (Path(__file__).resolve().parent / "app.py").exists() else Path.cwd()
if not report.exists():
    sys.exit(f"Report not found: {report}")
if not (root / "app.py").exists():
    sys.exit("Run this from inside the project folder (the one containing app.py).")

problems, warnings = [], []
for item in REQUIRED:
    if not (root / item).exists():
        problems.append(f"MISSING required: {item}")
for item in RECOMMENDED:
    if not (root / item).exists():
        warnings.append(f"missing (recommended): {item}")
app_src = (root / "app.py").read_text(encoding="utf-8", errors="ignore")
if "change-me-before-submission" in app_src:
    warnings.append("SECRET_KEY in app.py is still the placeholder. Change it to any long random text.")
if "your-video-link" in report.name.lower():
    warnings.append("Report file name looks like a placeholder.")

files = []
for p in sorted(root.rglob("*")):
    rel = p.relative_to(root)
    if p.is_dir() or any(part in SKIP_DIRS for part in rel.parts):
        continue
    if p.name in SKIP_FILES or p.suffix.lower() in SKIP_SUFFIXES:
        continue
    files.append((p, rel))

out = root.parent / f"{ROLL}_submission.zip"
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    z.write(report, report.name)
    for p, rel in files:
        z.write(p, f"{CODE_FOLDER_NAME}/{rel.as_posix()}")

print(f"\nCreated: {out}  ({out.stat().st_size / 1024:.0f} KB, {len(files) + 1} files)")
print("\nZip layout:")
with zipfile.ZipFile(out) as z:
    names = z.namelist()
    top = sorted({n.split('/')[0] for n in names})
    for t in top:
        count = sum(1 for n in names if n.split('/')[0] == t)
        print(f"  {t}{'/  (' + str(count) + ' files)' if t == CODE_FOLDER_NAME else ''}")
for w in warnings:
    print("WARNING:", w)
for p in problems:
    print("PROBLEM:", p)
print("\nRESULT:", "FIX THE PROBLEMS ABOVE, then run again." if problems else
      "OK. Now do the unzip test: extract to a NEW folder, create a venv, pip install -r requirements.txt, python app.py, log in.")
