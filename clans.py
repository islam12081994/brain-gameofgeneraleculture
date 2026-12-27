"""
clans.py - jouer en groupes : créer ou rejoindre un clan, classement des clans par XP,
et classement par clan à la fin d'une partie en room.
"""
import html
import secrets
import sqlite3
from contextlib import closing

import streamlit as st

import xp
from avatar import PHOTO_RE, avatar_html, prepare_image
from authentifications import DB_PATH, get_user_id
from i18n import get_lang, t
from user import rooms

MAX_MEMBRES = 30
# Avatars proposés pour un clan : ajoute les tiens, séparés par un espace.
AVATARS = {
    "animaux": "🦁 🐯 🐺 🦊 🐻 🐼 🐨 🐵 🦍 🐘 🦏 🦛 🐪 🦒 🐎 🦓 🦌 🐂 🐐 🐏 🐕 🐈 🐆 🐅 🐇 🦔 🦇 🦅 🦉 🦜 🦚 🦢 🐧 🐓 "
               "🐍 🦎 🐊 🐢 🐉 🦖 🐙 🦑 🦈 🐬 🐳 🐠 🦀 🦂 🕷️ 🐝 🦋 🐞 🦄",
    "personnages": "🥷 🧙 🧝 🧛 🧜 🧞 🧚 🦸 🦹 🤴 👸 👳 🧕 👲 🤵 👮 🕵️ 💂 👷 🧑‍🚀 🧑‍✈️ 🧑‍🚒 🧑‍⚕️ 🧑‍🔬 🧑‍💻 🧑‍🎓 🧑‍🏫 "
                   "🧑‍🍳 🧑‍🎨 🧑‍🌾 🏇 🤺 🧗 🏄 🧘 👨 👩 🧔 👴 👵 👦 👧",
    "symboles": "⚔️ 🛡️ 🏹 🗡️ 👑 🔥 ⚡ 🌙 ⭐ ☀️ 🌊 🌪️ ❄️ 🏔️ 🌴 🏰 🏯 🚀 💎 🧠 🎯 🏆",
}


def logo(embleme: str, taille: int = 28) -> str:
    """HTML du clan : sa photo (ronde) ou son avatar."""
    if PHOTO_RE.match(embleme or ""):
        return avatar_html(embleme, "", taille)
    return f'<span style="font-size:{int(taille * .8)}px">{html.escape(embleme or "")}</span>'


def _en_ligne(embleme: str, taille: int = 28) -> str:
    return f'<span style="display:inline-block;vertical-align:middle">{logo(embleme, taille)}</span>'


def changer_embleme(user_id: int, embleme: str) -> None:
    clan = mon_clan(user_id)
    if clan and chef(clan[0]) == user_id:                  # seul le chef change l'image du clan
        _requete("UPDATE clans SET emblem = ? WHERE id = ?", (embleme, clan[0]))


def _choisir_embleme(tx: dict, cle: str):
    """Avatar ou photo. Retourne l'image choisie, ou None si la photo envoyée est refusée."""
    categorie = st.radio(tx["embleme"], list(AVATARS), format_func=lambda c: tx[c], horizontal=True,
                         key=f"{cle}_cat")
    choix = st.radio(tx["embleme"], AVATARS[categorie].split(), horizontal=True, key=f"{cle}_{categorie}",
                     label_visibility="collapsed")
    fichier = st.file_uploader(tx["photo"], type=["png", "jpg", "jpeg", "webp"], key=f"{cle}_photo")
    if fichier is None:
        return choix
    photo, erreur = prepare_image(fichier.getvalue())      # même vérification que la photo de profil
    if erreur:
        st.error(t(erreur))
        return None
    st.markdown(logo(photo, 96), unsafe_allow_html=True)
    return photo


TXT = {
    "fr": {"titre": "Clans", "creer": "Créer un clan", "nom": "Nom du clan", "embleme": "Emblème",
           "rejoindre": "Rejoindre un clan", "code": "Code du clan", "quitter": "Quitter le clan",
           "membres": "Membres", "classement": "Classement des clans", "bataille": "Bataille des clans (moyenne par joueur)",
           "err_nom": "Nom déjà pris ou trop court (3 caractères minimum).", "err_code": "Code inconnu ou clan complet.",
           "vide": "Aucun clan pour le moment.", "confirmer": "Je confirme vouloir quitter", "guerre": "Guerre de clans", "defier": "Clan à défier", "envoyer": "Lancer le défi", "recu": "{clan} vous défie", "accepter": "Accepter", "refuser": "Refuser", "attente": "Défi envoyé à {clan}", "salle": "Ta room en attente", "lier": "Utiliser cette room", "aucune_salle": "Crée une room dans le tableau de bord, puis reviens ici pour la lier à la guerre.", "code_salle": "Guerre contre {clan} : rejoignez la room avec ce code", "historique": "Historique des guerres", "direct": "Score en direct", "egalite": "Égalité", "seul_chef": "Seul le chef gère les guerres.", "chef": "Chef", "photo": "Photo du clan (facultatif, remplace l'avatar)", "animaux": "Animaux", "personnages": "Personnages", "symboles": "Symboles", "changer": "Changer l'image du clan", "enregistrer": "Enregistrer"},
    "en": {"titre": "Clans", "creer": "Create a clan", "nom": "Clan name", "embleme": "Emblem",
           "rejoindre": "Join a clan", "code": "Clan code", "quitter": "Leave the clan",
           "membres": "Members", "classement": "Clan ranking", "bataille": "Clan battle (average per player)",
           "err_nom": "Name already taken or too short (3 characters minimum).", "err_code": "Unknown code or full clan.",
           "vide": "No clan yet.", "confirmer": "I confirm I want to leave", "guerre": "Clan war", "defier": "Clan to challenge", "envoyer": "Send challenge", "recu": "{clan} challenges you", "accepter": "Accept", "refuser": "Decline", "attente": "Challenge sent to {clan}", "salle": "Your waiting room", "lier": "Use this room", "aucune_salle": "Create a room in the dashboard, then come back to link it to the war.", "code_salle": "War against {clan}: join the room with this code", "historique": "War history", "direct": "Live score", "egalite": "Draw", "seul_chef": "Only the chief manages wars.", "chef": "Chief", "photo": "Clan photo (optional, replaces the avatar)", "animaux": "Animals", "personnages": "Characters", "symboles": "Symbols", "changer": "Change the clan picture", "enregistrer": "Save"},
    "ar": {"titre": "العشائر", "creer": "أنشئ عشيرة", "nom": "اسم العشيرة", "embleme": "الشعار",
           "rejoindre": "انضم إلى عشيرة", "code": "رمز العشيرة", "quitter": "غادر العشيرة",
           "membres": "الأعضاء", "classement": "ترتيب العشائر", "bataille": "معركة العشائر (المعدل لكل لاعب)",
           "err_nom": "الاسم مستعمل أو قصير جدا (3 أحرف على الأقل).", "err_code": "رمز غير معروف أو العشيرة ممتلئة.",
           "vide": "لا توجد عشائر بعد.", "confirmer": "أؤكد أنني أريد المغادرة", "guerre": "حرب العشائر", "defier": "العشيرة المراد تحديها", "envoyer": "أرسل التحدي", "recu": "{clan} تتحداكم", "accepter": "قبول", "refuser": "رفض", "attente": "تم إرسال التحدي إلى {clan}", "salle": "غرفتك في الانتظار", "lier": "استعمل هذه الغرفة", "aucune_salle": "أنشئ غرفة من لوحة التحكم ثم عد لربطها بالحرب.", "code_salle": "حرب ضد {clan}: انضموا إلى الغرفة بهذا الرمز", "historique": "سجل الحروب", "direct": "النتيجة المباشرة", "egalite": "تعادل", "seul_chef": "القائد فقط يدير الحروب.", "chef": "القائد", "photo": "صورة العشيرة (اختياري، تعوّض الرمز)", "animaux": "حيوانات", "personnages": "شخصيات", "symboles": "رموز", "changer": "تغيير صورة العشيرة", "enregistrer": "حفظ"},
}


def _db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.execute("CREATE TABLE IF NOT EXISTS clans (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                 "name TEXT UNIQUE NOT NULL COLLATE NOCASE, code TEXT UNIQUE NOT NULL, emblem TEXT NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS clan_members (user_id INTEGER PRIMARY KEY, "   # un seul clan par joueur
                 "username TEXT NOT NULL, clan_id INTEGER NOT NULL)")
    if "owner_id" not in [c[1] for c in conn.execute("PRAGMA table_info(clans)")]:
        conn.execute("ALTER TABLE clans ADD COLUMN owner_id INTEGER")
    conn.execute("CREATE TABLE IF NOT EXISTS clan_wars (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                 "a_id INTEGER NOT NULL, b_id INTEGER NOT NULL, a_name TEXT NOT NULL, b_name TEXT NOT NULL, "
                 "status TEXT NOT NULL DEFAULT 'pending', room_id INTEGER, a_score REAL, b_score REAL)")
    return conn


def mon_clan(user_id: int):
    """(id, nom, code, emblème) ou None."""
    with closing(_db()) as conn:
        return conn.execute("SELECT c.id, c.name, c.code, c.emblem FROM clans c "
                            "JOIN clan_members m ON m.clan_id = c.id WHERE m.user_id = ?", (user_id,)).fetchone()


def creer(user_id: int, username: str, nom: str, embleme: str) -> bool:
    nom = nom.strip()
    if len(nom) < 3 or mon_clan(user_id):
        return False
    with closing(_db()) as conn:
        try:
            cur = conn.execute("INSERT INTO clans (name, code, emblem, owner_id) VALUES (?, ?, ?, ?)",
                               (nom, secrets.token_hex(3).upper(), embleme, user_id))
            conn.execute("INSERT INTO clan_members VALUES (?, ?, ?)", (user_id, username, cur.lastrowid))
            conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False


def rejoindre(user_id: int, username: str, code: str) -> bool:
    if mon_clan(user_id):
        return False
    with closing(_db()) as conn:
        conn.execute("BEGIN IMMEDIATE")                 # évite de dépasser la limite à deux en même temps
        clan = conn.execute("SELECT id FROM clans WHERE code = ?", (code.strip().upper(),)).fetchone()
        ok = bool(clan) and conn.execute("SELECT COUNT(*) FROM clan_members WHERE clan_id = ?",
                                         clan).fetchone()[0] < MAX_MEMBRES
        if ok:
            conn.execute("INSERT INTO clan_members VALUES (?, ?, ?)", (user_id, username, clan[0]))
        conn.commit()
        return ok


def quitter(user_id: int) -> None:
    with closing(_db()) as conn:
        conn.execute("DELETE FROM clan_members WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM clans WHERE id NOT IN (SELECT clan_id FROM clan_members)")
        conn.execute("DELETE FROM clan_wars WHERE status != 'done' AND "
                     "(a_id NOT IN (SELECT id FROM clans) OR b_id NOT IN (SELECT id FROM clans))")
        conn.commit()


# --------------------------------------------------------------------------- #
# Guerre de clans
# --------------------------------------------------------------------------- #
def chef(clan_id: int):
    """Le créateur du clan ; s'il est parti, un autre membre."""
    with closing(_db()) as conn:
        row = conn.execute("SELECT m.user_id FROM clan_members m JOIN clans c ON c.id = m.clan_id WHERE c.id = ? "
                           "ORDER BY m.user_id = c.owner_id DESC, m.user_id LIMIT 1", (clan_id,)).fetchone()
    return row[0] if row else None


def _requete(sql: str, args=()):
    with closing(_db()) as conn:
        rows = conn.execute(sql, args).fetchall()
        conn.commit()
    return rows


def defier(user_id: int, cible: int) -> None:
    mien = mon_clan(user_id)
    if not mien or chef(mien[0]) != user_id or mien[0] == cible:
        return
    _requete("INSERT INTO clan_wars (a_id, b_id, a_name, b_name) "
             "SELECT a.id, b.id, a.name, b.name FROM clans a, clans b WHERE a.id = ? AND b.id = ? "
             "AND NOT EXISTS (SELECT 1 FROM clan_wars WHERE status IN ('pending', 'accepted') "
             "AND ((a_id = a.id AND b_id = b.id) OR (a_id = b.id AND b_id = a.id)))", (mien[0], cible))


def repondre(user_id: int, guerre_id: int, accepte: bool) -> None:
    mien = mon_clan(user_id)
    if mien and chef(mien[0]) == user_id:                 # seul le chef du clan défié peut répondre
        _requete("UPDATE clan_wars SET status = ? WHERE id = ? AND b_id = ? AND status = 'pending'",
                 ("accepted" if accepte else "refused", guerre_id, mien[0]))


def lier_room(user_id: int, guerre_id: int, code: str) -> None:
    mien, room = mon_clan(user_id), rooms.get_room(code)
    if (mien and chef(mien[0]) == user_id and room and room["host_id"] == user_id
            and room["status"] == rooms.WAITING):
        _requete("UPDATE clan_wars SET room_id = ? WHERE id = ? AND status = 'accepted' AND room_id IS NULL "
                 "AND ? IN (a_id, b_id) AND NOT EXISTS (SELECT 1 FROM clan_wars WHERE room_id = ?)",
                 (room["id"], guerre_id, mien[0], room["id"]))


def _scores(room_id: int, a_id: int, b_id: int):
    """Moyenne par joueur de chaque clan ; None si aucun joueur du clan n'a répondu."""
    equipes = {a_id: [], b_id: []}
    for joueur in rooms.scoreboard(room_id):
        clan = mon_clan(joueur["user_id"])
        if clan and clan[0] in equipes and joueur["answered"]:
            equipes[clan[0]].append(joueur["score"])
    return [sum(v) / len(v) if v else None for v in (equipes[a_id], equipes[b_id])]


def _cloturer(guerre_id: int, room_id: int, a_id: int, b_id: int) -> None:
    a, b = _scores(room_id, a_id, b_id)
    if a is None or b is None:                            # un clan n'a pas joué : la guerre reste à jouer
        _requete("UPDATE clan_wars SET room_id = NULL WHERE id = ? AND status = 'accepted'", (guerre_id,))
    else:
        _requete("UPDATE clan_wars SET status = 'done', a_score = ?, b_score = ? WHERE id = ?", (a, b, guerre_id))


def _mettre_a_jour() -> None:
    """Clôture les guerres dont la room est finie ; libère celles dont la room a disparu."""
    for gid, a_id, b_id, room_id, statut in _requete(
            "SELECT w.id, w.a_id, w.b_id, w.room_id, r.status FROM clan_wars w LEFT JOIN rooms r ON r.id = w.room_id "
            "WHERE w.status = 'accepted' AND w.room_id IS NOT NULL"):
        if statut == rooms.FINISHED:
            _cloturer(gid, room_id, a_id, b_id)
        elif statut not in (rooms.WAITING, rooms.PLAYING):
            _requete("UPDATE clan_wars SET room_id = NULL WHERE id = ?", (gid,))


def score_direct(room_id: int) -> None:
    """Score de la guerre liée à cette room (rien si la room n'est pas une guerre)."""
    for a_id, b_id, a_nom, b_nom in _requete("SELECT a_id, b_id, a_name, b_name FROM clan_wars WHERE room_id = ?",
                                             (room_id,)):
        tx = TXT.get(get_lang(), TXT["fr"])
        a, b = _scores(room_id, a_id, b_id)
        st.subheader(f'⚔️ {tx["direct"]}')
        gauche, droite = st.columns(2)
        gauche.metric(a_nom, f"{a or 0:.2f}")
        droite.metric(b_nom, f"{b or 0:.2f}")


def _guerres(user_id: int, clan, tx: dict) -> None:
    _mettre_a_jour()
    st.subheader(f'⚔️ {tx["guerre"]}')
    cid = clan[0]
    est_chef = chef(cid) == user_id
    autres = dict(_requete("SELECT id, name FROM clans WHERE id != ?", (cid,)))
    if not est_chef:
        st.caption(tx["seul_chef"])
    elif autres:
        cible = st.selectbox(tx["defier"], list(autres), format_func=autres.get, key="war_cible")
        st.button(tx["envoyer"], key="war_send", on_click=defier, args=(user_id, cible))

    ouvertes = _requete("SELECT w.id, w.a_id, w.a_name, w.b_name, w.status, r.code FROM clan_wars w "
                        "LEFT JOIN rooms r ON r.id = w.room_id "
                        "WHERE ? IN (w.a_id, w.b_id) AND w.status IN ('pending', 'accepted')", (cid,))
    for gid, a_id, a_nom, b_nom, statut, code in ouvertes:
        adversaire = b_nom if a_id == cid else a_nom
        if statut == "pending" and a_id == cid:
            st.info(tx["attente"].format(clan=adversaire))
        elif statut == "pending":
            st.warning(tx["recu"].format(clan=adversaire))
            if est_chef:
                oui, non = st.columns(2)
                oui.button(tx["accepter"], key=f"war_ok_{gid}", on_click=repondre, args=(user_id, gid, True))
                non.button(tx["refuser"], key=f"war_no_{gid}", on_click=repondre, args=(user_id, gid, False))
        elif code:
            st.success(tx["code_salle"].format(clan=adversaire))
            st.code(code)
        else:
            st.write(f"⚔️ {a_nom} / {b_nom}")
            if est_chef:
                salles = {r["code"]: r["name"] for r in rooms.list_user_rooms(user_id)
                          if r["status"] == rooms.WAITING and r["host_id"] == user_id}
                if not salles:
                    st.caption(tx["aucune_salle"])
                else:
                    choix = st.selectbox(tx["salle"], list(salles), format_func=salles.get, key=f"war_room_{gid}")
                    st.button(tx["lier"], key=f"war_link_{gid}", on_click=lier_room, args=(user_id, gid, choix))

    finies = _requete("SELECT a_name, b_name, a_score, b_score FROM clan_wars "
                      "WHERE ? IN (a_id, b_id) AND status = 'done' ORDER BY id DESC LIMIT 20", (cid,))
    if finies:
        st.write(f'**{tx["historique"]}**')
        for a_nom, b_nom, a, b in finies:
            gagnant = tx["egalite"] if round(a, 2) == round(b, 2) else f"🏆 {a_nom if a > b else b_nom}"
            st.text(f"{a_nom} {a:.2f} - {b:.2f} {b_nom} : {gagnant}")


def clans_page(user: dict) -> None:
    tx = TXT.get(get_lang(), TXT["fr"])
    uid = get_user_id(user["username"])
    st.title(tx["titre"])
    with closing(_db()) as conn:
        membres = conn.execute("SELECT user_id, username, clan_id FROM clan_members").fetchall()
        clans = conn.execute("SELECT id, name, emblem FROM clans").fetchall()
    points = {m[0]: xp.stats(m[0])[0] for m in membres}
    clan = mon_clan(uid)

    if clan:
        st.markdown(f'<h3>{_en_ligne(clan[3], 72)} {html.escape(clan[1])}</h3>', unsafe_allow_html=True)
        if chef(clan[0]) == uid:
            with st.expander(tx["changer"]):
                image = _choisir_embleme(tx, "clan_modif")
                if st.button(tx["enregistrer"], key="clan_save", disabled=image is None):
                    changer_embleme(uid, image)
                    st.rerun()
        st.write(tx["code"])
        st.code(clan[2])                                # à partager avec les amis
        st.write(f'**{tx["membres"]}**')
        for m_uid, nom, _ in sorted((m for m in membres if m[2] == clan[0]), key=lambda m: -points[m[0]]):
            st.text(f'{nom} : {points[m_uid]} XP' + (f' ({tx["chef"]})' if m_uid == chef(clan[0]) else ""))
        _guerres(uid, clan, tx)
        st.divider()
        if st.checkbox(tx["confirmer"], key="clan_conf") and st.button(tx["quitter"], key="clan_quit"):
            quitter(uid)
            st.rerun()
    else:
        creation, adhesion = st.tabs([tx["creer"], tx["rejoindre"]])
        with creation:
            nom = st.text_input(tx["nom"], max_chars=24, key="clan_nom")
            embleme = _choisir_embleme(tx, "clan_nouveau")
            if st.button(tx["creer"], key="clan_creer", type="primary", disabled=embleme is None):
                if creer(uid, user["username"], nom, embleme):
                    st.rerun()
                st.error(tx["err_nom"])
        with adhesion:
            code = st.text_input(tx["code"], max_chars=6, key="clan_code")
            if st.button(tx["rejoindre"], key="clan_join", type="primary"):
                if rejoindre(uid, user["username"], code):
                    st.rerun()
                st.error(tx["err_code"])

    st.subheader(tx["classement"])
    lignes = sorted(((sum(points[m[0]] for m in membres if m[2] == cid), sum(m[2] == cid for m in membres), nom, emb)
                     for cid, nom, emb in clans), reverse=True)
    if not lignes:
        st.info(tx["vide"])
    for rang, (total, nb, nom, emb) in enumerate(lignes, start=1):
        st.markdown(f"**{rang}.** {_en_ligne(emb)} {html.escape(nom)} : {total} XP ({nb} 👤)", unsafe_allow_html=True)


def bataille(room_id: int) -> None:
    """À la fin d'une room : résultat de la guerre si la room en est une, sinon classement des clans."""
    guerre = _requete("SELECT id, a_id, b_id, status FROM clan_wars WHERE room_id = ?", (room_id,))
    if guerre:
        gid, a_id, b_id, statut = guerre[0]
        a, b = _scores(room_id, a_id, b_id)
        if a is not None and b is not None:               # recalculé aussi après une correction de l'hôte
            score_direct(room_id)
            _cloturer(gid, room_id, a_id, b_id)
            return
        if statut == "accepted":
            _cloturer(gid, room_id, a_id, b_id)
    equipes = {}
    for joueur in rooms.scoreboard(room_id):
        clan = mon_clan(joueur["user_id"])
        if clan and joueur["answered"]:
            equipes.setdefault((clan[3], clan[1]), []).append(joueur["score"])
    if len(equipes) < 2:
        return
    tx = TXT.get(get_lang(), TXT["fr"])
    st.subheader(tx["bataille"])
    classement = sorted(equipes.items(), key=lambda e: -sum(e[1]) / len(e[1]))
    for rang, ((emb, nom), scores) in enumerate(classement, start=1):
        st.markdown(f"**{rang}.** {_en_ligne(emb)} {html.escape(nom)} : {sum(scores) / len(scores):.2f} ({len(scores)} 👤)",
                    unsafe_allow_html=True)