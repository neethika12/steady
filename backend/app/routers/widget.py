"""The Mac widget's one request: today at a glance (tasks, habits, money, Inbox count).

Read-only. Reached with a widget key (Authorization: Bearer stdy_…) or a signed-in browser;
see the authenticate middleware in app/main.py. Nothing here writes, so a key can't change data.
"""

from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import Ctx, get_ctx, load_settings
from app.models import FinanceAccount, FinanceRecurring, Task, User
from app.services import finance as finance_service
from app.services import habits as habit_service
from app.services import tasks as task_service

router = APIRouter(prefix="/api/widget", tags=["widget"])

PRIORITY = {"high": 0, "medium": 1, "low": 2}


def _tasks(db: Session, ctx: Ctx) -> dict:
    day = task_service.build_days(db, ctx, [ctx.today])[0]
    items = [p for p in day.plans if p.state != "cancelled"]
    # Open ones first (by time, then priority), then finished ones.
    items.sort(key=lambda p: (p.state in ("completed", "not_completed", "partial"),
                              p.planned_time is None, p.planned_time.isoformat() if p.planned_time else "",
                              PRIORITY.get(p.task.priority, 1)))
    return {
        "done": day.stats.completed, "total": day.stats.counted, "pct": day.stats.completion_pct,
        "items": [{"title": p.task.title, "priority": p.task.priority, "state": p.state,
                   "time": p.planned_time.isoformat(timespec="minutes") if p.planned_time else None,
                   "end_time": p.planned_end_time.isoformat(timespec="minutes") if p.planned_end_time else None}
                  for p in items[:12]],
    }


def _habits(db: Session, ctx: Ctx) -> dict:
    view = habit_service.day_view(db, ctx, ctx.today)
    rows = view["scheduled"] + view["weekly"]
    return {
        "done": view["progress"]["done"], "scheduled": view["progress"]["scheduled"],
        "items": [{"name": i["habit"].name, "status": i["status"], "kind": i["habit"].kind,
                   "value": i["value"], "target": i["target_value"],
                   "streak": (i["streak"] or {}).get("value", 0) if isinstance(i["streak"], dict) else 0}
                  for i in rows[:12]],
    }


def _money(db: Session, ctx: Ctx, currency: str) -> dict:
    set_up = (db.scalar(select(func.count()).select_from(FinanceAccount)) or 0) > 0
    month_start = ctx.today.replace(day=1)
    txs = finance_service.transactions_between(db, month_start, ctx.today)
    spent = lambda rows: sum(t.amount_cents for t in rows if t.kind == "expense")  # noqa: E731
    horizon = ctx.today + timedelta(days=7)
    bills = []
    for r in db.scalars(select(FinanceRecurring).where(FinanceRecurring.paused_at.is_(None),
                                                       FinanceRecurring.kind == "expense")):
        due = finance_service.next_on(r)
        if due <= horizon:
            bills.append({"name": r.name, "amount_cents": r.amount_cents, "on": due})
    bills.sort(key=lambda b: b["on"])
    return {
        "set_up": set_up, "currency": currency,
        "spent_today_cents": spent([t for t in txs if t.occurred_on == ctx.today]),
        "spent_month_cents": spent(txs),
        "bills_next_7_days": bills[:5],
    }


@router.get("/summary")
def summary(db: Session = Depends(get_db), ctx: Ctx = Depends(get_ctx)) -> dict:
    settings = load_settings(db)
    me = db.get(User, db.info["user_id"])
    inbox = db.scalar(select(func.count()).select_from(Task).where(
        Task.planned_date.is_(None), Task.origin == "inbox", Task.status == "active", Task.archived_at.is_(None))) or 0
    return {
        "date": ctx.today,
        "name": (me.name if me else None),
        "generated_at": ctx.now,
        "tasks": _tasks(db, ctx),
        "habits": _habits(db, ctx),
        "money": _money(db, ctx, settings.currency),
        "inbox_count": inbox,
    }
