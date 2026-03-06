"""
База данных — SQLite, всё локально, бесплатно
"""
import sqlite3
import json
from datetime import date, datetime
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "lifecoach.db"


def get_conn():
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    c = conn.cursor()

    c.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        user_id     INTEGER PRIMARY KEY,
        username    TEXT,
        created_at  TEXT DEFAULT (datetime('now')),
        week_number INTEGER DEFAULT 1,
        total_points REAL DEFAULT 0,
        streak_days  INTEGER DEFAULT 0,
        last_active  TEXT,
        last_bot_msg_id INTEGER DEFAULT NULL,
        settings     TEXT DEFAULT '{}'
    );

    CREATE TABLE IF NOT EXISTS daily_logs (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id     INTEGER,
        log_date    TEXT,
        points      REAL DEFAULT 0,
        target      REAL DEFAULT 100,
        actions     TEXT DEFAULT '{}',
        mood        INTEGER DEFAULT 5,
        energy      INTEGER DEFAULT 5,
        notes       TEXT DEFAULT '',
        ai_used     INTEGER DEFAULT 0,
        created_at  TEXT DEFAULT (datetime('now')),
        UNIQUE(user_id, log_date)
    );

    CREATE TABLE IF NOT EXISTS actions_log (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id     INTEGER,
        log_date    TEXT,
        action_key  TEXT,
        value       REAL DEFAULT 1,
        points      REAL,
        ts          TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS streaks (
        user_id         INTEGER PRIMARY KEY,
        no_masturbation INTEGER DEFAULT 0,
        no_junk_food    INTEGER DEFAULT 0,
        ege_study       INTEGER DEFAULT 0,
        workout         INTEGER DEFAULT 0,
        best_no_mast    INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS goals_progress (
        user_id     INTEGER,
        goal_key    TEXT,
        value       REAL DEFAULT 0,
        updated_at  TEXT DEFAULT (datetime('now')),
        PRIMARY KEY (user_id, goal_key)
    );

    CREATE TABLE IF NOT EXISTS ai_usage (
        user_id     INTEGER,
        use_date    TEXT,
        count       INTEGER DEFAULT 0,
        PRIMARY KEY (user_id, use_date)
    );

    CREATE TABLE IF NOT EXISTS journal (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id     INTEGER,
        entry_date  TEXT,
        entry_type  TEXT,
        content     TEXT,
        ts          TEXT DEFAULT (datetime('now'))
    );
    """)
    conn.commit()
    conn.close()

    # Миграция: добавляем колонку если её нет (для старых БД)
    conn = get_conn()
    try:
        conn.execute("ALTER TABLE users ADD COLUMN last_bot_msg_id INTEGER DEFAULT NULL")
        conn.commit()
    except Exception:
        pass  # колонка уже есть
    conn.close()


# ──────────────────────────────────────────────

def ensure_user(user_id: int, username: str = ""):
    conn = get_conn()
    conn.execute(
        "INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)",
        (user_id, username)
    )
    conn.execute(
        "INSERT OR IGNORE INTO streaks (user_id) VALUES (?)",
        (user_id,)
    )
    conn.commit()
    conn.close()


def get_user(user_id: int) -> dict | None:
    conn = get_conn()
    row = conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def update_user(user_id: int, **kwargs):
    if not kwargs:
        return
    sets = ", ".join(f"{k}=?" for k in kwargs)
    vals = list(kwargs.values()) + [user_id]
    conn = get_conn()
    conn.execute(f"UPDATE users SET {sets} WHERE user_id=?", vals)
    conn.commit()
    conn.close()


# ──────────────────────────────────────────────
# DAILY LOG
# ──────────────────────────────────────────────

def get_today_log(user_id: int) -> dict:
    today = date.today().isoformat()
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM daily_logs WHERE user_id=? AND log_date=?",
        (user_id, today)
    ).fetchone()
    if not row:
        # Вычисляем таргет на сегодня
        user = conn.execute("SELECT week_number FROM users WHERE user_id=?", (user_id,)).fetchone()
        week = user["week_number"] if user else 1
        target = 100 + (week - 1) * 10
        conn.execute(
            "INSERT INTO daily_logs (user_id, log_date, target) VALUES (?,?,?)",
            (user_id, today, target)
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM daily_logs WHERE user_id=? AND log_date=?",
            (user_id, today)
        ).fetchone()
    conn.close()
    return dict(row)


def add_points(user_id: int, action_key: str, points: float, value: float = 1):
    today = date.today().isoformat()

    # Сначала убеждаемся что запись за сегодня существует
    get_today_log(user_id)

    conn = get_conn()
    # Читаем actions из уже существующей строки
    row = conn.execute(
        "SELECT actions FROM daily_logs WHERE user_id=? AND log_date=?",
        (user_id, today)
    ).fetchone()
    actions = json.loads(row["actions"] if row and row["actions"] else "{}")
    actions[action_key] = actions.get(action_key, 0) + value

    conn.execute(
        "UPDATE daily_logs SET points=points+?, actions=? WHERE user_id=? AND log_date=?",
        (points, json.dumps(actions), user_id, today)
    )
    conn.execute(
        "UPDATE users SET total_points=total_points+?, last_active=? WHERE user_id=?",
        (points, datetime.now().isoformat(), user_id)
    )
    conn.execute(
        "INSERT INTO actions_log (user_id, log_date, action_key, value, points) VALUES (?,?,?,?,?)",
        (user_id, today, action_key, value, points)
    )
    conn.commit()
    conn.close()


def get_week_stats(user_id: int) -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        """SELECT log_date, points, target, mood, energy
           FROM daily_logs WHERE user_id=?
           ORDER BY log_date DESC LIMIT 7""",
        (user_id,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ──────────────────────────────────────────────
# STREAKS
# ──────────────────────────────────────────────

def get_streaks(user_id: int) -> dict:
    conn = get_conn()
    row = conn.execute("SELECT * FROM streaks WHERE user_id=?", (user_id,)).fetchone()
    conn.close()
    return dict(row) if row else {}


def update_streak(user_id: int, streak_key: str, increment: bool = True):
    today = date.today().isoformat()
    conn = get_conn()
    if increment:
        # Проверяем — не инкрементили ли уже сегодня
        last_key = f"streak_last_{streak_key}"
        user = conn.execute("SELECT settings FROM users WHERE user_id=?", (user_id,)).fetchone()
        settings = json.loads(user["settings"] if user and user["settings"] else "{}")

        if settings.get(last_key) == today:
            conn.close()
            return  # уже засчитано сегодня

        # Обновляем дату последнего инкремента
        settings[last_key] = today
        conn.execute(
            "UPDATE users SET settings=? WHERE user_id=?",
            (json.dumps(settings), user_id)
        )
        conn.execute(
            f"UPDATE streaks SET {streak_key}={streak_key}+1 WHERE user_id=?",
            (user_id,)
        )
        if streak_key == "no_masturbation":
            conn.execute(
                "UPDATE streaks SET best_no_mast=MAX(best_no_mast, no_masturbation) WHERE user_id=?",
                (user_id,)
            )
    else:
        conn.execute(
            f"UPDATE streaks SET {streak_key}=0 WHERE user_id=?",
            (user_id,)
        )
    conn.commit()
    conn.close()


def reset_streak(user_id: int, streak_key: str):
    update_streak(user_id, streak_key, increment=False)


# ──────────────────────────────────────────────
# AI USAGE
# ──────────────────────────────────────────────

def get_ai_usage_today(user_id: int) -> int:
    today = date.today().isoformat()
    conn = get_conn()
    row = conn.execute(
        "SELECT count FROM ai_usage WHERE user_id=? AND use_date=?",
        (user_id, today)
    ).fetchone()
    conn.close()
    return row["count"] if row else 0


def increment_ai_usage(user_id: int):
    today = date.today().isoformat()
    conn = get_conn()
    conn.execute(
        """INSERT INTO ai_usage (user_id, use_date, count) VALUES (?,?,1)
           ON CONFLICT(user_id, use_date) DO UPDATE SET count=count+1""",
        (user_id, today)
    )
    conn.commit()
    conn.close()


# ──────────────────────────────────────────────
# JOURNAL
# ──────────────────────────────────────────────

def add_journal_entry(user_id: int, entry_type: str, content: str):
    today = date.today().isoformat()
    conn = get_conn()
    conn.execute(
        "INSERT INTO journal (user_id, entry_date, entry_type, content) VALUES (?,?,?,?)",
        (user_id, today, entry_type, content)
    )
    conn.commit()
    conn.close()


def get_journal_entries(user_id: int, entry_type: str = None, limit: int = 7) -> list[dict]:
    conn = get_conn()
    if entry_type:
        rows = conn.execute(
            "SELECT * FROM journal WHERE user_id=? AND entry_type=? ORDER BY ts DESC LIMIT ?",
            (user_id, entry_type, limit)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM journal WHERE user_id=? ORDER BY ts DESC LIMIT ?",
            (user_id, limit)
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ──────────────────────────────────────────────
# GOALS
# ──────────────────────────────────────────────

def update_goal(user_id: int, goal_key: str, value: float):
    conn = get_conn()
    conn.execute(
        """INSERT INTO goals_progress (user_id, goal_key, value, updated_at)
           VALUES (?,?,?,datetime('now'))
           ON CONFLICT(user_id, goal_key) DO UPDATE SET value=?, updated_at=datetime('now')""",
        (user_id, goal_key, value, value)
    )
    conn.commit()
    conn.close()


def get_goals(user_id: int) -> dict:
    conn = get_conn()
    rows = conn.execute(
        "SELECT goal_key, value FROM goals_progress WHERE user_id=?", (user_id,)
    ).fetchall()
    conn.close()
    return {r["goal_key"]: r["value"] for r in rows}


# ──────────────────────────────────────────────
# WEEKLY CHECK
# ──────────────────────────────────────────────

def get_pattern_analysis(user_id: int) -> dict:
    """Анализируем паттерны последних 30 дней для предсказания срывов"""
    conn = get_conn()
    rows = conn.execute(
        """SELECT log_date, points, target, mood, energy, actions
           FROM daily_logs WHERE user_id=? ORDER BY log_date DESC LIMIT 30""",
        (user_id,)
    ).fetchall()
    conn.close()

    if not rows:
        return {}

    data = [dict(r) for r in rows]

    # Находим дни с низким баллом
    low_days = []
    for d in data:
        ratio = d["points"] / d["target"] if d["target"] > 0 else 0
        if ratio < 0.5:
            try:
                wd = datetime.fromisoformat(d["log_date"]).weekday()
                low_days.append(wd)
            except Exception:
                pass

    weekday_names = ["Пн","Вт","Ср","Чт","Пт","Сб","Вс"]
    risky_days = []
    for wd in set(low_days):
        if low_days.count(wd) >= 2:
            risky_days.append(weekday_names[wd])

    avg_points = sum(d["points"] for d in data) / len(data)
    avg_mood = sum(d["mood"] for d in data if d["mood"]) / len(data)

    return {
        "risky_days": risky_days,
        "avg_points": round(avg_points, 1),
        "avg_mood": round(avg_mood, 1),
        "total_days": len(data),
    }
