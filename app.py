import os
import random
import string
from datetime import datetime, timedelta, timezone
from functools import wraps

import requests
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "learnex.db")

app = Flask(__name__, static_folder="static", static_url_path="")
app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{DB_PATH}"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SECRET_KEY"] = os.environ.get("LEARNEX_SECRET", "dev-secret-change-me")
app.config["GROQ_API_KEY"] = os.environ.get("GROQ_API_KEY", "")
app.config["GROQ_MODEL"] = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
app.config["GROQ_BASE_URL"] = os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1/chat/completions")
CORS(app)
db = SQLAlchemy(app)
serializer = URLSafeTimedSerializer(app.config["SECRET_KEY"])


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_verified = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class ClassEnrollment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    title = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class Material(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    class_id = db.Column(db.Integer, db.ForeignKey("class_enrollment.id"), nullable=False)
    title = db.Column(db.String(255), nullable=False)
    content = db.Column(db.Text, nullable=False)
    resource_url = db.Column(db.String(500), default="")
    ai_summary = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class Mastery(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    class_id = db.Column(db.Integer, db.ForeignKey("class_enrollment.id"), nullable=False)
    topic = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(32), nullable=False)
    notes = db.Column(db.Text, default="")
    ai_coach_tip = db.Column(db.Text, default="")
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class TutoringSession(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    class_id = db.Column(db.Integer, db.ForeignKey("class_enrollment.id"), nullable=False)
    topic = db.Column(db.String(255), nullable=False)
    session_time = db.Column(db.DateTime, nullable=False)
    duration_minutes = db.Column(db.Integer, default=30)
    mode = db.Column(db.String(20), default="video")
    notes = db.Column(db.Text, default="")
    ai_lesson_plan = db.Column(db.Text, default="")


class QuizAttempt(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    class_id = db.Column(db.Integer, db.ForeignKey("class_enrollment.id"), nullable=False)
    kind = db.Column(db.String(20), nullable=False)
    score = db.Column(db.Float, default=0)
    ai_feedback = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class QuizQuestion(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(db.Integer, db.ForeignKey("quiz_attempt.id"), nullable=False)
    prompt = db.Column(db.Text, nullable=False)
    correct_answer = db.Column(db.String(255), nullable=False)
    user_answer = db.Column(db.String(255), default="")


class UserSettings(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), unique=True, nullable=False)
    theme = db.Column(db.String(20), default="dark-pro")
    study_pace = db.Column(db.String(30), default="balanced")
    email_notifications = db.Column(db.Boolean, default=True)


class SessionToken(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    token = db.Column(db.String(255), unique=True, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)


def now_utc():
    return datetime.now(timezone.utc)


def make_token(length=40):
    chars = string.ascii_letters + string.digits
    return "".join(random.choice(chars) for _ in range(length))


def auth_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        token = auth_header.replace("Bearer ", "")
        session = SessionToken.query.filter_by(token=token).first()
        if not session or session.expires_at < now_utc():
            return jsonify({"error": "Unauthorized"}), 401
        user = User.query.get(session.user_id)
        if not user:
            return jsonify({"error": "Unauthorized"}), 401
        request.current_user = user
        return fn(*args, **kwargs)

    return wrapper


def ai_enabled():
    return bool(app.config.get("GROQ_API_KEY"))


def ai_chat(system_prompt: str, user_prompt: str, temperature: float = 0.7) -> str:
    if not ai_enabled():
        return "[AI disabled] Add GROQ_API_KEY to enable AI features."

    payload = {
        "model": app.config["GROQ_MODEL"],
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    headers = {
        "Authorization": f"Bearer {app.config['GROQ_API_KEY']}",
        "Content-Type": "application/json",
    }
    try:
        response = requests.post(app.config["GROQ_BASE_URL"], json=payload, headers=headers, timeout=25)
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        return content.strip()
    except Exception as exc:  # fallback keeps app usable when API is unavailable
        return f"[AI error fallback] {exc}"


def to_class_dict(c):
    return {"id": c.id, "title": c.title, "description": c.description}


def generate_questions_ai(subject: str, kind: str, count: int):
    prompt = (
        f"Generate {count} brand-new {kind} questions for {subject}. "
        "Return strict JSON array with objects: {prompt, answer}. No markdown."
    )
    raw = ai_chat(
        "You are an expert exam writer. You must output clean, valid JSON only.",
        prompt,
        temperature=0.9,
    )
    try:
        data = response_json_or_none(raw)
        if isinstance(data, list) and data:
            clean = []
            for item in data[:count]:
                if isinstance(item, dict):
                    clean.append(
                        {
                            "prompt": str(item.get("prompt", "Write about the topic in depth.")).strip(),
                            "correct_answer": str(item.get("answer", "Expected answer unavailable")).strip(),
                        }
                    )
            if clean:
                return clean
    except Exception:
        pass

    # deterministic fallback if AI response is malformed
    base = [
        "Explain and apply {concept} in {subject} to a fresh scenario.",
        "Solve a realistic {subject} challenge using {concept}.",
        "Compare two methods in {subject} and justify when to use each.",
        "Design a step-by-step strategy for a {subject} problem involving {concept}.",
    ]
    concepts = [
        "critical reasoning",
        "data interpretation",
        "problem decomposition",
        "causal modeling",
        "proof structure",
        "optimization",
        "systems thinking",
        "argument quality",
    ]
    random.shuffle(concepts)
    out = []
    for i in range(count):
        out.append(
            {
                "prompt": random.choice(base).format(subject=subject, concept=concepts[i % len(concepts)]),
                "correct_answer": f"Model answer should demonstrate mastery of {concepts[i % len(concepts)]}.",
            }
        )
    return out


def response_json_or_none(raw: str):
    import json

    candidate = raw.strip()
    if candidate.startswith("```"):
        candidate = candidate.strip("`")
        if candidate.startswith("json"):
            candidate = candidate[4:].strip()
    return json.loads(candidate)


@app.route("/")
def root():
    return send_from_directory("static", "index.html")


@app.get("/api/meta")
def meta():
    return jsonify(
        {
            "ai_enabled": ai_enabled(),
            "ai_provider": "Groq",
            "model": app.config["GROQ_MODEL"],
        }
    )


@app.post("/api/auth/register")
def register():
    payload = request.get_json(force=True)
    email = payload.get("email", "").strip().lower()
    name = payload.get("name", "").strip()
    password = payload.get("password", "")
    if not email or not name or len(password) < 8:
        return jsonify({"error": "Provide name, email, and password (min 8 chars)."}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({"error": "Email already exists."}), 409

    user = User(email=email, name=name, password_hash=generate_password_hash(password))
    db.session.add(user)
    db.session.commit()
    db.session.add(UserSettings(user_id=user.id))
    db.session.commit()

    token = serializer.dumps({"email": user.email}, salt="verify-email")
    verify_link = f"http://localhost:5000/api/auth/verify-email?token={token}"
    print(f"[LEARNEX EMAIL] Verify {email}: {verify_link}")

    return jsonify({"message": "Registered. Check your email to verify account.", "debug_verify_link": verify_link})


@app.get("/api/auth/verify-email")
def verify_email():
    token = request.args.get("token", "")
    try:
        data = serializer.loads(token, salt="verify-email", max_age=60 * 60 * 24)
    except SignatureExpired:
        return jsonify({"error": "Verification token expired."}), 400
    except BadSignature:
        return jsonify({"error": "Invalid verification token."}), 400

    user = User.query.filter_by(email=data.get("email")).first()
    if not user:
        return jsonify({"error": "User not found."}), 404

    user.is_verified = True
    db.session.commit()
    return jsonify({"message": "Email verified! You can now login."})


@app.post("/api/auth/login")
def login():
    payload = request.get_json(force=True)
    email = payload.get("email", "").strip().lower()
    password = payload.get("password", "")

    user = User.query.filter_by(email=email).first()
    if not user or not check_password_hash(user.password_hash, password):
        return jsonify({"error": "Invalid email/password."}), 401
    if not user.is_verified:
        return jsonify({"error": "Please verify email before login."}), 403

    token = make_token()
    session = SessionToken(user_id=user.id, token=token, expires_at=now_utc() + timedelta(days=7))
    db.session.add(session)
    db.session.commit()
    return jsonify({"token": token, "user": {"id": user.id, "name": user.name, "email": user.email}})


@app.get("/api/classes")
@auth_required
def list_classes():
    classes = ClassEnrollment.query.filter_by(user_id=request.current_user.id).all()
    return jsonify([to_class_dict(c) for c in classes])


@app.post("/api/classes")
@auth_required
def add_class():
    payload = request.get_json(force=True)
    c = ClassEnrollment(
        user_id=request.current_user.id,
        title=payload.get("title", "Untitled Class").strip(),
        description=payload.get("description", "").strip(),
    )
    db.session.add(c)
    db.session.commit()
    return jsonify(to_class_dict(c)), 201


@app.post("/api/classes/<int:class_id>/materials")
@auth_required
def add_material(class_id):
    payload = request.get_json(force=True)
    summary = ai_chat(
        "You summarize notes for students. Keep it concise and structured.",
        f"Create a summary + key points + next study steps for: {payload.get('content', '')}",
        temperature=0.4,
    )
    m = Material(
        class_id=class_id,
        title=payload.get("title", "").strip() or "Material",
        content=payload.get("content", "").strip(),
        resource_url=payload.get("resource_url", "").strip(),
        ai_summary=summary,
    )
    db.session.add(m)
    db.session.commit()
    return jsonify({"id": m.id, "title": m.title, "ai_summary": m.ai_summary}), 201


@app.get("/api/classes/<int:class_id>/materials")
@auth_required
def list_materials(class_id):
    materials = Material.query.filter_by(class_id=class_id).all()
    return jsonify(
        [
            {
                "id": m.id,
                "title": m.title,
                "content": m.content,
                "resource_url": m.resource_url,
                "ai_summary": m.ai_summary,
                "created_at": m.created_at.isoformat(),
            }
            for m in materials
        ]
    )


@app.post("/api/classes/<int:class_id>/mastery")
@auth_required
def add_mastery(class_id):
    payload = request.get_json(force=True)
    coach_tip = ai_chat(
        "You are a supportive tutor. Give a quick improvement tip.",
        f"Class topic: {payload.get('topic','')}. Status: {payload.get('status','')}. Notes: {payload.get('notes','')}",
        temperature=0.6,
    )
    row = Mastery(
        user_id=request.current_user.id,
        class_id=class_id,
        topic=payload.get("topic", "").strip(),
        status=payload.get("status", "not-understood"),
        notes=payload.get("notes", ""),
        ai_coach_tip=coach_tip,
    )
    db.session.add(row)
    db.session.commit()
    return jsonify({"id": row.id, "topic": row.topic, "status": row.status, "ai_coach_tip": row.ai_coach_tip}), 201


@app.get("/api/classes/<int:class_id>/mastery")
@auth_required
def list_mastery(class_id):
    rows = Mastery.query.filter_by(class_id=class_id, user_id=request.current_user.id).all()
    return jsonify(
        [
            {
                "id": r.id,
                "topic": r.topic,
                "status": r.status,
                "notes": r.notes,
                "ai_coach_tip": r.ai_coach_tip,
            }
            for r in rows
        ]
    )


@app.post("/api/classes/<int:class_id>/tutoring")
@auth_required
def add_tutoring(class_id):
    payload = request.get_json(force=True)
    when = datetime.fromisoformat(payload.get("session_time"))
    lesson_plan = ai_chat(
        "Create tutoring plans with timeboxed agenda.",
        f"Build a {payload.get('duration_minutes', 45)} minute plan for {payload.get('topic','')}.",
        temperature=0.5,
    )
    s = TutoringSession(
        user_id=request.current_user.id,
        class_id=class_id,
        topic=payload.get("topic", "Focused review"),
        session_time=when,
        duration_minutes=int(payload.get("duration_minutes", 30)),
        mode=payload.get("mode", "video"),
        notes=payload.get("notes", ""),
        ai_lesson_plan=lesson_plan,
    )
    db.session.add(s)
    db.session.commit()
    return jsonify({"id": s.id, "topic": s.topic, "ai_lesson_plan": s.ai_lesson_plan}), 201


@app.get("/api/classes/<int:class_id>/tutoring")
@auth_required
def list_tutoring(class_id):
    sessions = TutoringSession.query.filter_by(class_id=class_id, user_id=request.current_user.id).order_by(TutoringSession.session_time).all()
    return jsonify(
        [
            {
                "id": s.id,
                "topic": s.topic,
                "session_time": s.session_time.isoformat(),
                "duration_minutes": s.duration_minutes,
                "mode": s.mode,
                "notes": s.notes,
                "ai_lesson_plan": s.ai_lesson_plan,
            }
            for s in sessions
        ]
    )


@app.post("/api/classes/<int:class_id>/assessments/start")
@auth_required
def start_assessment(class_id):
    payload = request.get_json(force=True)
    kind = payload.get("kind", "quiz")
    class_obj = ClassEnrollment.query.filter_by(id=class_id, user_id=request.current_user.id).first()
    if not class_obj:
        return jsonify({"error": "Class not found"}), 404

    n = 5 if kind == "quiz" else 10 if kind == "practice" else 20
    questions = generate_questions_ai(class_obj.title, kind, n)

    attempt = QuizAttempt(user_id=request.current_user.id, class_id=class_id, kind=kind)
    db.session.add(attempt)
    db.session.flush()

    for q in questions:
        db.session.add(QuizQuestion(attempt_id=attempt.id, prompt=q["prompt"], correct_answer=q["correct_answer"]))
    db.session.commit()

    return jsonify(
        {
            "attempt_id": attempt.id,
            "kind": kind,
            "questions": [
                {"id": q.id, "prompt": q.prompt}
                for q in QuizQuestion.query.filter_by(attempt_id=attempt.id).all()
            ],
        }
    )


@app.post("/api/assessments/<int:attempt_id>/submit")
@auth_required
def submit_assessment(attempt_id):
    payload = request.get_json(force=True)
    answers = payload.get("answers", {})
    qs = QuizQuestion.query.filter_by(attempt_id=attempt_id).all()

    score = 0
    answer_blob = []
    for q in qs:
        ua = answers.get(str(q.id), "")
        q.user_answer = ua
        answer_blob.append(f"Q: {q.prompt}\nA: {ua}\n")
        if ua.strip():
            score += 1

    final = round((score / max(len(qs), 1)) * 100, 2)
    attempt = QuizAttempt.query.get(attempt_id)
    attempt.score = final
    attempt.ai_feedback = ai_chat(
        "You are an exam coach. Give concise feedback and action steps.",
        f"Assessment score: {final}. Answers:\n" + "\n".join(answer_blob[:8]),
        temperature=0.4,
    )
    db.session.commit()
    return jsonify({"attempt_id": attempt_id, "score": final, "ai_feedback": attempt.ai_feedback})


@app.get("/api/classes/<int:class_id>/assessments")
@auth_required
def list_assessments(class_id):
    attempts = QuizAttempt.query.filter_by(class_id=class_id, user_id=request.current_user.id).order_by(QuizAttempt.created_at.desc()).all()
    result = []
    for a in attempts:
        result.append(
            {
                "id": a.id,
                "kind": a.kind,
                "score": a.score,
                "ai_feedback": a.ai_feedback,
                "created_at": a.created_at.isoformat(),
                "questions": [
                    {
                        "id": q.id,
                        "prompt": q.prompt,
                        "user_answer": q.user_answer,
                    }
                    for q in QuizQuestion.query.filter_by(attempt_id=a.id).all()
                ],
            }
        )
    return jsonify(result)


@app.get("/api/settings")
@auth_required
def get_settings():
    s = UserSettings.query.filter_by(user_id=request.current_user.id).first()
    return jsonify({"theme": s.theme, "study_pace": s.study_pace, "email_notifications": s.email_notifications})


@app.put("/api/settings")
@auth_required
def update_settings():
    s = UserSettings.query.filter_by(user_id=request.current_user.id).first()
    payload = request.get_json(force=True)
    s.theme = payload.get("theme", s.theme)
    s.study_pace = payload.get("study_pace", s.study_pace)
    s.email_notifications = bool(payload.get("email_notifications", s.email_notifications))
    db.session.commit()
    return jsonify({"message": "Settings updated"})


if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)
