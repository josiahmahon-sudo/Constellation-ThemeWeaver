"""Seed the database with demo data to preview the dashboard without real credentials."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from datetime import datetime, timedelta
from db.database import init_db, SessionLocal
from db import crud

init_db()
db = SessionLocal()

# Create a fake successful pipeline run
run = crud.create_pipeline_run(db)

# Insert some raw requests
samples = [
    ("outlook", "mail-001", "Can we get dark mode? My eyes hurt after long sessions.", "alice@acme.com", 0),
    ("outlook", "mail-002", "Would love a dark theme option for evening use.", "bob@acme.com", 0),
    ("teams",   "msg-101",  "Dark mode please! Everyone in my team wants this.", "Carol D.", 0),
    ("nps_tracker", "nps-1", "The export to CSV is broken — it times out on large datasets.", None, 0),
    ("nps_tracker", "nps-2", "Export functionality needs improvement, CSV download crashes.", None, 0),
    ("feature_portal", "fp-1", "Bulk export to Excel/CSV with filters", None, 12),
    ("feature_portal", "fp-2", "API rate limit is too low, we hit it constantly", None, 8),
    ("outlook", "mail-003", "The 100 req/min API cap is killing our integration", "dev@partner.com", 0),
    ("ado",     "wi-501",   "User Story: Increase API rate limits for enterprise tier", None, 0),
    ("teams",   "msg-202",  "Notification emails are going to spam — need better email domain setup", "Dave K.", 0),
]

raw_objs = []
for source, sid, text, author, votes in samples:
    r = crud.upsert_raw_request(db, source, sid, text, author=author, votes=votes, pipeline_run_id=run.id)
    if r:
        raw_objs.append(r)

# Create extracted requests
ext_data = [
    (0, "Dark mode / dark theme for the UI", "Eye strain during long evening sessions", 0.95),
    (1, "Dark mode support", "User comfort, accessibility", 0.90),
    (2, "Dark mode toggle", "Team-wide request, high visibility", 0.92),
    (3, "Fix CSV export timeout on large datasets", "Data exports are unusable for large accounts", 0.97),
    (4, "Improve CSV/Excel export reliability", "Export crashes with current data volumes", 0.88),
    (5, "Bulk export to Excel/CSV with column filtering", "No way to get filtered data out", 0.85),
    (6, "Raise API rate limit above 100 req/min", "Current limit breaks production integrations", 0.96),
    (7, "Higher API rate limits for enterprise plans", "Integration partner hitting limits constantly", 0.94),
    (8, "Enterprise-tier API rate limit increase", "Blocking partner integrations", 0.91),
    (9, "Fix email deliverability / SPF/DKIM setup", "Notification emails going to spam", 0.82),
]

ext_ids = []
for i, (raw_idx, fr, pain, conf) in enumerate(ext_data):
    saved = crud.save_extracted_requests(
        db, raw_objs[raw_idx].id,
        [{"feature_request": fr, "user_pain": pain, "confidence": conf}],
        run.id
    )
    ext_ids.extend([e.id for e in saved])

# Create themes
themes_data = [
    ("Dark Mode / Night Theme", "Users want a dark color scheme to reduce eye strain during extended use.", "high", [0,1,2]),
    ("Data Export Improvements", "Users need reliable CSV/Excel export that handles large datasets without timing out.", "high", [3,4,5]),
    ("API Rate Limit Increase", "Integration partners and enterprise customers are regularly hitting the 100 req/min cap.", "high", [6,7,8]),
    ("Email Deliverability", "Notification emails are landing in spam due to email configuration issues.", "medium", [9]),
]

source_map = {r.id: r.source for r in raw_objs}

for title, desc, priority, req_indices in themes_data:
    theme = crud.save_theme(db, title=title, description=desc, priority_signal=priority, pipeline_run_id=run.id)
    linked_ext_ids = [ext_ids[i] for i in req_indices if i < len(ext_ids)]
    crud.link_theme_requests(db, theme.id, linked_ext_ids)

    # source breakdown (approximate)
    sources = {}
    for raw in raw_objs:
        sources[raw.source] = sources.get(raw.source, 0) + 1

    sample_reqs = [ext_data[i][1] for i in req_indices]
    summary = (
        f"Multiple users across email, Teams, and the feature portal are requesting {title.lower()}. "
        f"This is a '{priority}' priority item based on frequency and pain intensity. "
        "Consider scoping this for the next sprint."
    )
    crud.update_theme_summary(db, theme.id, summary, len(req_indices),
                               {s: 1 for s in set(raw_objs[i].source for i in req_indices if i < len(raw_objs))})

crud.finish_pipeline_run(db, run.id, "success", {
    "raw_fetched": len(raw_objs),
    "extracted_count": len(ext_ids),
    "themes_count": len(themes_data),
})

print(f"Demo data seeded: {len(raw_objs)} raw requests, {len(ext_ids)} extracted, {len(themes_data)} themes.")
db.close()
