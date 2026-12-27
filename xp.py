"""
xp.py - points d'expérience, niveaux, tâches du jour et calendrier.
Une seule table (xp_log) : tout le reste est calculé à partir d'elle.
"""
import calendar
import html
import sqlite3
import time
from contextlib import closing
from datetime import date, datetime, timedelta, timezone

import streamlit as st

import matieres
from authentifications import DB_PATH, get_user_id
from i18n import get_lang, ia_language
from user import rooms

TUNIS = timezone(timedelta(hours=1))        # la « journée » change à minuit, heure de Tunis
# (clé, objectif, bonus XP) : modifie ici pour changer les tâches
TACHES = (("parties", 1, 20), ("reponses", 10, 30), ("justes", 5, 40))
# Défi du jour : réussir 3 des 5 questions sur un thème tiré au hasard.
BUT_DEFI, BONUS_DEFI, NB_DEFI = 3, 80, 5


def taches_du(jour: str) -> tuple:
    """Les tâches d'une date « AAAA-MM-JJ »."""
    return TACHES + ((f"mat:defi:{jour}", BUT_DEFI, BONUS_DEFI),)


def _libelle(cle: str, tx: dict) -> str:
    if cle.startswith("mat:defi:"):
        return tx["tache_defi"].format(m=matieres.theme_du_jour(cle[9:], get_lang()))
    return tx[cle]


# Missions : gagnées une seule fois, en plus des tâches du jour. (clé, objectif, XP)
MISSIONS = (("m_debut", 1, 50), ("m_parties", 10, 150), ("m_justes", 100, 200), ("m_parfait", 1, 100),
            ("m_multi", 5, 100), ("m_victoire", 1, 150), ("m_hote", 1, 80), ("m_serie", 3, 75))

# 1000 grades = 10 familles (noms g1..g10 dans TXT) x 100 rangs chacune.
NB_GRADES = 1000
ICONES = ("🥚", "🌱", "🥋", "🏹", "🗡️", "⚔️", "🛡️", "🏯", "🐉", "👑")

TXT = {
    "fr": {"titre": "Mes quêtes", "niveau": "Niveau {n}", "suite": "{a} / {b} XP vers le niveau suivant",
           "jour": "Tâches du jour", "parties": "Terminer une partie", "reponses": "Répondre à 10 questions",
           "justes": "Réussir 5 questions", "legende": "★2 = 2 tâches terminées ce jour-là", "tache_defi": "Défi du jour : 3 bonnes réponses sur « {m} »", "defi_titre": "Thème du jour", "defi_jouer": "Jouer le défi", "retour": "Retour aux quêtes", "preparation": "Préparation des questions…",
          
          
           "jours": "Lu Ma Me Je Ve Sa Di", "missions": "Missions",
           "m_debut": "Terminer ta première partie", "m_parties": "Terminer 10 parties",
           "m_justes": "Réussir 100 questions", "m_parfait": "Faire un sans-faute (5 questions ou plus)",
           "m_multi": "Jouer 5 parties en room", "m_victoire": "Gagner une room à plusieurs",
           "m_hote": "Organiser une room avec un autre joueur", "m_serie": "Jouer 3 jours de suite", "onglet_jour": "Tâches du jour", "onglet_prog": "Missions et grades", "aide": "Clique sur une date illuminée pour voir ses tâches.", "grades": "Grades", "prochain": "Encore {n} XP pour le grade suivant",
           "g1": "Novice", "g2": "Apprenti", "g3": "Élève", "g4": "Archer", "g5": "Guerrier", "g6": "Samouraï", "g7": "Gardien", "g8": "Maître", "g9": "Seigneur Dragon", "g10": "Shogun"},
    "en": {"titre": "My quests", "niveau": "Level {n}", "suite": "{a} / {b} XP to the next level",
           "jour": "Today's tasks", "parties": "Finish one game", "reponses": "Answer 10 questions",
           "justes": "Get 5 questions right", "legende": "★2 = 2 tasks completed that day", "tache_defi": "Daily challenge: 3 right answers on “{m}”", "defi_titre": "Theme of the day", "defi_jouer": "Play the challenge", "retour": "Back to quests", "preparation": "Preparing the questions…",
          
          
           "jours": "Mo Tu We Th Fr Sa Su", "missions": "Missions",
           "m_debut": "Finish your first game", "m_parties": "Finish 10 games",
           "m_justes": "Get 100 questions right", "m_parfait": "Play a perfect game (5+ questions)",
           "m_multi": "Play 5 room games", "m_victoire": "Win a multiplayer room",
           "m_hote": "Host a room with another player", "m_serie": "Play 3 days in a row", "onglet_jour": "Daily tasks", "onglet_prog": "Missions and ranks", "aide": "Click a highlighted date to see its tasks.", "grades": "Ranks", "prochain": "{n} XP to the next rank",
           "g1": "Novice", "g2": "Apprentice", "g3": "Student", "g4": "Archer", "g5": "Warrior", "g6": "Samurai", "g7": "Guardian", "g8": "Master", "g9": "Dragon Lord", "g10": "Shogun"},
    "ar": {"titre": "مهامي", "niveau": "المستوى {n}", "suite": "{a} / {b} نقطة خبرة للمستوى التالي",
           "jour": "مهام اليوم", "parties": "أنهِ لعبة واحدة", "reponses": "أجب عن 10 أسئلة",
           "justes": "أجب بشكل صحيح عن 5 أسئلة", "legende": "★2 = مهمتان منجزتان في ذلك اليوم", "tache_defi": "تحدي اليوم: 3 إجابات صحيحة في «{m}»", "defi_titre": "موضوع اليوم", "defi_jouer": "العب التحدي", "retour": "العودة إلى المهام", "preparation": "جاري إعداد الأسئلة…",
          
          
           "jours": "إثن ثلا أرب خمي جمع سبت أحد", "missions": "المهمات الكبرى",
           "m_debut": "أنهِ لعبتك الأولى", "m_parties": "أنهِ 10 ألعاب",
           "m_justes": "أجب بشكل صحيح عن 100 سؤال", "m_parfait": "العب دون أي خطأ (5 أسئلة أو أكثر)",
           "m_multi": "العب 5 ألعاب في غرفة", "m_victoire": "افز في غرفة مع لاعبين آخرين",
           "m_hote": "نظّم غرفة مع لاعب آخر", "m_serie": "العب 3 أيام متتالية", "onglet_jour": "مهام اليوم", "onglet_prog": "المهمات والرتب", "aide": "اضغط على تاريخ مضيء لعرض مهامه.", "grades": "الرتب", "prochain": "بقي {n} نقطة خبرة للرتبة التالية",
           "g1": "مبتدئ", "g2": "متدرّب", "g3": "تلميذ", "g4": "رامي السهام", "g5": "محارب", "g6": "ساموراي", "g7": "حارس", "g8": "معلّم", "g9": "سيد التنين", "g10": "شوغون"},
}


def _db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.execute("""CREATE TABLE IF NOT EXISTS xp_log (
        user_id INTEGER NOT NULL, game TEXT NOT NULL, question_id TEXT NOT NULL,
        day TEXT NOT NULL, pct REAL NOT NULL,
        PRIMARY KEY (user_id, game, question_id))""")
    if "matiere" not in [c[1] for c in conn.execute("PRAGMA table_info(xp_log)")]:
        conn.execute("ALTER TABLE xp_log ADD COLUMN matiere TEXT")
    return conn


def aujourdhui():
    return datetime.now(TUNIS).date()


def record(username: str, game: str, answers: dict, questions: list) -> None:
    """Enregistre les réponses d'une partie terminée. Sans doublon, même si la page se recharge.
    Si l'hôte corrige un score, il est mis à jour (le jour d'origine est gardé)."""
    uid = get_user_id(username)
    textes = {q["id"]: q["question"] for q in questions}
    lignes = [(uid, game, str(qid), aujourdhui().isoformat(), float(a.get("score") or 0),
               matieres.matiere_de(textes.get(qid, "")))
              for qid, a in answers.items()
              if a.get("choice", -1) != -1 or a.get("text")]      # sans réponse = pas d'XP
    if uid is None or not lignes:
        return
    with closing(_db()) as conn:
        conn.executemany(
            "INSERT INTO xp_log (user_id, game, question_id, day, pct, matiere) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (user_id, game, question_id) DO UPDATE SET pct = excluded.pct", lignes)
        conn.commit()


def missions(user_id: int) -> dict:
    """{clé: progression}. Une mission réussie est gardée dans xp_missions, même si la room est supprimée."""
    with closing(_db()) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS xp_missions "
                     "(user_id INTEGER NOT NULL, mission TEXT NOT NULL, PRIMARY KEY (user_id, mission))")
        rows = conn.execute("SELECT day, game, pct FROM xp_log WHERE user_id = ?", (user_id,)).fetchall()
        finies = conn.execute(
            "SELECT id, host_id FROM rooms WHERE status = ? AND (host_id = ? OR id IN "
            "(SELECT room_id FROM room_players WHERE user_id = ?))", (rooms.FINISHED, user_id, user_id)).fetchall()
        acquises = {r[0] for r in conn.execute("SELECT mission FROM xp_missions WHERE user_id = ?", (user_id,))}

        parties = {}
        for _, game, pct in rows:
            parties.setdefault(game, []).append(pct)
        serie = meilleure = 0
        precedent = None
        for jour in sorted({date.fromisoformat(r[0]) for r in rows}):
            serie = serie + 1 if precedent and (jour - precedent).days == 1 else 1
            meilleure, precedent = max(meilleure, serie), jour

        victoires = hote = 0
        for room_id, host_id in finies:
            classement = rooms.scoreboard(room_id)
            if host_id == user_id:
                hote += any(j["user_id"] != user_id and j["answered"] for j in classement)
            if len(classement) > 1 and classement[0]["score"] > 0:
                victoires += any(j["user_id"] == user_id and j["score"] == classement[0]["score"] for j in classement)

        p = {"m_debut": len(parties), "m_parties": len(parties), "m_justes": sum(r[2] > 50 for r in rows),
             "m_parfait": sum(len(v) >= 5 and min(v) >= 99 for v in parties.values()),
             "m_multi": sum(g.startswith("room:") for g in parties),
             "m_victoire": victoires, "m_hote": hote, "m_serie": meilleure}
        for cle, but, _ in MISSIONS:
            if cle in acquises:
                p[cle] = but
            elif p[cle] >= but:
                conn.execute("INSERT OR IGNORE INTO xp_missions VALUES (?, ?)", (user_id, cle))
        conn.commit()
    return p


def stats(user_id: int):
    """(XP total, {jour: progression}). Par réponse : 2 XP + 1 XP par tranche de 10 %, plus les bonus des tâches."""
    jours, parties, total = {}, {}, 0
    with closing(_db()) as conn:
        rows = conn.execute("SELECT day, game, pct, matiere FROM xp_log WHERE user_id = ?", (user_id,)).fetchall()
    for day, game, pct, matiere in rows:
        j = jours.setdefault(day, {"parties": 0, "reponses": 0, "justes": 0})
        j["reponses"] += 1
        j["justes"] += pct > 50
        if matiere:                                       # seules les réponses justes comptent
            j[f"mat:{matiere}"] = j.get(f"mat:{matiere}", 0) + (pct > 50)
        parties.setdefault(day, set()).add(game)
        total += 2 + round(pct / 10)
    for day, j in jours.items():
        j["parties"] = len(parties[day])
        total += sum(bonus for cle, but, bonus in taches_du(day) if j.get(cle, 0) >= but)
    faites = missions(user_id)
    total += sum(bonus for cle, but, bonus in MISSIONS if faites[cle] >= but)
    return total, jours


def niveau(total: int):
    """(niveau, XP dans le niveau, XP nécessaires). Niveau 1 -> 2 : 100 XP, puis 200, 300..."""
    n = 1
    while total >= n * 100:
        total -= n * 100
        n += 1
    return n, total, n * 100


def xp_grade(n: int) -> int:
    """XP nécessaire pour le grade n (1 à 1000). Grade 2 : 50 XP, grade 1000 : environ 100 000 XP."""
    return 50 * (n - 1) + (n - 1) ** 2 // 20


def grade(total: int) -> int:
    """Grade actuel (1 à 1000)."""
    bas, haut = 1, NB_GRADES
    while bas < haut:
        milieu = (bas + haut + 1) // 2
        if total >= xp_grade(milieu):
            bas = milieu
        else:
            haut = milieu - 1
    return bas


def _infos(n: int, tx: dict):
    """(nom, icône, couleur) du grade n. Chaque grade a une teinte différente de ses voisins."""
    famille, rang = divmod(n - 1, 100)
    return f'{html.escape(tx[f"g{famille + 1}"])} {rang + 1}', ICONES[famille], f"hsl({n * 137.5 % 360:.0f},85%,66%)"


def _grades(total: int, tx: dict) -> str:
    n = grade(total)
    nom, icone, couleur = _infos(n, tx)
    bloc = (f'<div style="border:3px solid {couleur};border-radius:14px;padding:.8rem;text-align:center;'
            f'background:rgba(0,0,0,.6);color:{couleur};font-size:1.6rem;font-weight:700">'
            f'{icone} {nom}<br><small>{n} / {NB_GRADES}</small></div>')
    if n < NB_GRADES:
        debut, fin = xp_grade(n), xp_grade(n + 1)
        reste = html.escape(tx["prochain"].format(n=fin - total))
        bloc += (f'<div style="height:12px;border-radius:6px;background:rgba(0,0,0,.6);margin-top:.5rem">'
                 f'<div style="height:100%;border-radius:6px;background:{couleur};'
                 f'width:{100 * (total - debut) / (fin - debut):.1f}%"></div></div><small>{reste}</small>')
    return bloc


def _echelle(total: int, tx: dict, famille: int) -> str:
    """Les 100 grades d'une famille (0 à 9), dans un cadre défilant."""
    lignes, actuel = "", grade(total)
    for n in range(famille * 100 + 1, famille * 100 + 101):
        nom, icone, couleur = _infos(n, tx)
        lignes += (f'<div style="display:flex;justify-content:space-between;padding:.4rem .8rem;margin:4px 0;'
                   f'border-radius:8px;background:rgba(0,0,0,.6);border-inline-start:10px solid {couleur};'
                   f'color:{couleur}"><span>{"✅" if n <= actuel else "🔒"} {icone} {nom}</span>'
                   f'<span>{xp_grade(n)} XP</span></div>')
    return f'<div style="max-height:360px;overflow-y:auto">{lignes}</div>'


def _faites(progres: dict, jour: str) -> int:
    return sum(progres.get(c, 0) >= but for c, but, _ in taches_du(jour))


def notification() -> None:
    """Pastille rouge sur le bouton Quêtes (2e du menu) : nombre de tâches du jour encore à faire.
    Faite en CSS pour ne pas changer le texte du bouton, ce qui pourrait réinitialiser le menu."""
    user = st.session_state.get("user") or {}
    with closing(_db()) as conn:
        rows = conn.execute("SELECT game, pct, matiere FROM xp_log WHERE user_id = ? AND day = ?",
                            (get_user_id(user.get("username")), aujourdhui().isoformat())).fetchall()
    progres = {"parties": len({r[0] for r in rows}), "reponses": len(rows), "justes": sum(r[1] > 50 for r in rows)}
    for _, pct, matiere in rows:
        if matiere:
            progres[f"mat:{matiere}"] = progres.get(f"mat:{matiere}", 0) + (pct > 50)
    jour = aujourdhui().isoformat()
    reste = len(taches_du(jour)) - _faites(progres, jour)
    if reste:
        st.markdown('<style>.st-key-topbar [role="radiogroup"] > label:nth-of-type(2)::after{'
                    f'content:"{reste}";margin-inline-start:6px;min-width:1.3rem;height:1.3rem;border-radius:999px;'
                    'background:#E5202E;color:#fff;font-size:.75rem;font-weight:700;display:inline-flex;'
                    'align-items:center;justify-content:center}</style>', unsafe_allow_html=True)


def _fenetre_taches(date_iso: str, progres: dict, tx: dict) -> None:
    @st.dialog(f'{tx["onglet_jour"]} : {date_iso}')
    def fenetre():
        for cle, but, bonus in taches_du(date_iso):
            fait = min(progres.get(cle, 0), but)
            st.progress(fait / but, text=f'{"✅" if fait >= but else "⬜"} {_libelle(cle, tx)} : {fait}/{but} (+{bonus} XP)')

    fenetre()


# Garde les 7 colonnes côte à côte, même sur téléphone.
CSS = """<style>
.st-key-xp_cal [data-testid="stHorizontalBlock"]{flex-wrap:nowrap;gap:4px;direction:ltr}
.st-key-xp_cal [data-testid="stColumn"]{min-width:0;flex:1 1 0}
.st-key-xp_cal button{width:100%;padding:.25rem 0;min-width:0}
.st-key-xp_cal button p{font-size:.8rem}
</style>"""


def _calendrier(jours: dict, tx: dict) -> None:
    today = aujourdhui()
    decalage = st.session_state.get("xp_mois", 0)
    annee, mois = divmod(today.year * 12 + today.month - 1 + decalage, 12)
    mois += 1
    gauche, milieu, droite = st.columns([1, 3, 1])
    gauche.button("◀", key="xp_prev", on_click=st.session_state.__setitem__, args=("xp_mois", decalage - 1))
    milieu.markdown(f"**{mois:02d} / {annee}**")
    droite.button("▶", key="xp_next", disabled=decalage >= 0,
                  on_click=st.session_state.__setitem__, args=("xp_mois", decalage + 1))
    st.markdown(CSS, unsafe_allow_html=True)
    choisie = None
    with st.container(key="xp_cal"):
        for colonne, nom in zip(st.columns(7), tx["jours"].split()):
            colonne.caption(nom)
        for semaine in calendar.Calendar().monthdayscalendar(annee, mois):
            for colonne, d in zip(st.columns(7), semaine):
                if not d:
                    continue
                jour = date(annee, mois, d)
                iso = jour.isoformat()
                faites = _faites(jours.get(iso, {}), iso)
                # Illuminée (cliquable) : aujourd'hui, ou un jour où le joueur a joué.
                if colonne.button(f"{d} ★{faites}" if faites else str(d), key=f"xp_d_{iso}",
                                  type="primary" if jour == today else "secondary",
                                  disabled=jour != today and iso not in jours):
                    choisie = iso
    st.caption(f'{tx["aide"]} {tx["legende"]}')
    if choisie:
        _fenetre_taches(choisie, jours.get(choisie, {}), tx)


def _lancer_defi(tx: dict) -> None:
    """Génère les questions du thème du jour et démarre une partie solo."""
    from user import questions_ai                          # import ici pour éviter une boucle d'imports
    jour = aujourdhui().isoformat()
    try:
        with st.spinner(tx["preparation"]):
            questions = questions_ai.generate_mixed(matieres.theme_du_jour(jour, get_lang()), NB_DEFI,
                                                    "moyen", "qcm", langue=ia_language())
    except Exception as erreur:                            # clé, réseau, quota...
        st.error(str(erreur))
        return
    matieres.marquer(f"defi:{jour}", questions)
    st.session_state["solo"] = {
        "questions": [{"id": i, **q} for i, q in enumerate(questions)], "answers": {},
        "time": rooms.DEFAULT_TIME, "started": {}, "wager_level": 0, "run": time.time_ns(),
        "countdown_until": time.time() + rooms.COUNTDOWN_SECONDS, "defi": True,
    }
    st.session_state["game_last_solo"] = None
    st.rerun()


def quests_page(user: dict) -> None:
    tx = TXT.get(get_lang(), TXT["fr"])
    uid = get_user_id(user["username"])
    if (st.session_state.get("solo") or {}).get("defi"):   # défi en cours : la partie se joue ici
        from user.game import play
        if st.button(f'← {tx["retour"]}', key="defi_retour"):
            st.session_state["solo"] = None
            st.rerun()
        play(user)
        return
    total, jours = stats(uid)
    n, a, b = niveau(total)
    st.title(tx["titre"])
    st.subheader(f'{tx["niveau"].format(n=n)} ({total} XP)')
    st.progress(a / b, text=tx["suite"].format(a=a, b=b))
    st.markdown(_grades(total, tx), unsafe_allow_html=True)

    onglet_jour, onglet_prog = st.tabs([f'📅 {tx["onglet_jour"]}', f'🏆 {tx["onglet_prog"]}'])
    with onglet_jour:
        st.info(f'🎲 {tx["defi_titre"]} : **{matieres.theme_du_jour(aujourdhui().isoformat(), get_lang())}**')
        if st.button(tx["defi_jouer"], key="defi_jouer", type="primary"):
            _lancer_defi(tx)
        _calendrier(jours, tx)
    with onglet_prog:
        st.subheader(tx["missions"])
        avancement = missions(uid)
        for cle, but, bonus in MISSIONS:
            fait = min(avancement[cle], but)
            st.progress(fait / but, text=f'{"🏆" if fait >= but else "🎯"} {tx[cle]} : {fait}/{but} (+{bonus} XP)')

        st.subheader(tx["grades"])
        famille = st.selectbox(tx["grades"], range(10), index=(grade(total) - 1) // 100, key="xp_famille",
                               format_func=lambda f: f'{ICONES[f]} {tx[f"g{f + 1}"]} ({f * 100 + 1}-{f * 100 + 100})',
                               label_visibility="collapsed")
        st.markdown(_echelle(total, tx, famille), unsafe_allow_html=True)