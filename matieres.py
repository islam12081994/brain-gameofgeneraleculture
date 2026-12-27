"""
matieres.py - thème du jour inventé par l'IA, et mémoire des questions qui en font partie.
"""
import hashlib
import json
import sqlite3
import time
from contextlib import closing

from authentifications import DB_PATH

def _db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.execute("CREATE TABLE IF NOT EXISTS question_matieres (cle TEXT PRIMARY KEY, matiere TEXT NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS daily_theme (day TEXT PRIMARY KEY, fr TEXT, en TEXT, ar TEXT)")
    return conn


SECOURS = ("Culture générale", "General knowledge", "الثقافة العامة")   # si l'IA ne répond pas
_apres_echec = 0.0


def _inventer(anciens: list) -> tuple:
    """Demande à l'IA un thème de quiz différent des précédents."""
    from user import questions_ai
    reponse = questions_ai._client().chat.completions.create(
        model=questions_ai.MODEL,
        messages=[{"role": "user", "content":
                   "Invent one random, specific theme for a general-audience quiz, from any field of knowledge. "
                   f"It must differ clearly from these: {', '.join(anciens) or 'none'}. "
                   'Reply with JSON only: {"fr": "...", "en": "...", "ar": "..."} (2 to 5 words each).'}],
        response_format={"type": "json_object"},
        temperature=1.0,
    )
    theme = json.loads(reponse.choices[0].message.content)
    valeurs = tuple(str(theme[k]).strip()[:60] for k in ("fr", "en", "ar"))
    if not all(valeurs):
        raise ValueError("thème vide")
    return valeurs


def theme_du_jour(jour: str, lang: str = "fr") -> str:
    """Le premier affichage du jour crée le thème ; il est ensuite le même pour tous les joueurs."""
    global _apres_echec
    lecture = "SELECT fr, en, ar FROM daily_theme WHERE day = ?"
    with closing(_db()) as conn:
        theme = conn.execute(lecture, (jour,)).fetchone()
        anciens = [r[0] for r in conn.execute("SELECT fr FROM daily_theme ORDER BY day DESC LIMIT 30")]
    if not theme and jour == time.strftime("%Y-%m-%d", time.gmtime(time.time() + 3600)) and time.time() > _apres_echec:
        try:
            nouveau = _inventer(anciens)
            with closing(_db()) as conn:
                conn.execute("INSERT OR IGNORE INTO daily_theme VALUES (?, ?, ?, ?)", (jour, *nouveau))
                conn.commit()
                theme = conn.execute(lecture, (jour,)).fetchone()
        except Exception:                                  # clé, réseau, quota : nouvel essai dans 1 minute
            _apres_echec = time.time() + 60
    fr, en, ar = theme or SECOURS
    return {"fr": fr, "ar": ar}.get(lang, en)


def _cle(question: str) -> str:
    return hashlib.sha1(question.strip().encode("utf-8")).hexdigest()


def marquer(etiquette: str, questions: list) -> None:
    with closing(_db()) as conn:
        conn.executemany("INSERT OR REPLACE INTO question_matieres VALUES (?, ?)",
                         [(_cle(q["question"]), etiquette) for q in questions])
        conn.commit()


def matiere_de(question: str):
    with closing(_db()) as conn:
        row = conn.execute("SELECT matiere FROM question_matieres WHERE cle = ?", (_cle(question),)).fetchone()
    return row[0] if row else None