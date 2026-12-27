"""
social.py - espace social : publications (joueurs et clans), réactions, commentaires et chat
(général, clan, privé). Les textes des joueurs sont toujours échappés avant affichage.
"""
import base64
import html
import io
import sqlite3
import time
from contextlib import closing

import streamlit as st
from PIL import Image, ImageOps

import clans
from authentifications import DB_PATH, ROLE_ADMIN, get_avatar, get_user_id, get_user_role
from avatar import MAX_PIXELS, avatar_html
from i18n import get_lang

REACTIONS = ("👍", "❤️", "😂", "😮", "😢", "🔥")
MAX_POST, MAX_MSG, MAX_PHOTO = 2000, 500, 3 * 1024 * 1024

TXT = {
    "fr": {"titre": "Communauté", "fil": "Publications", "chat": "Chat", "ecrire": "Quoi de neuf ?",
           "photo": "Ajouter une photo", "public": "Tout le monde", "mon_clan": "Mon clan seulement",
           "visibilite": "Visible par", "au_nom": "Publier au nom du clan", "publier": "Publier",
           "commentaires": "Commentaires", "envoyer": "Envoyer", "supprimer": "Supprimer", "vide": "Rien pour le moment.",
           "general": "Général", "clan": "Mon clan", "prive": "Privé", "avec": "Discuter avec",
           "message": "Ton message", "err_photo": "Photo refusée (PNG, JPEG ou WEBP, 3 Mo maximum)."},
    "en": {"titre": "Community", "fil": "Posts", "chat": "Chat", "ecrire": "What's new?",
           "photo": "Add a photo", "public": "Everyone", "mon_clan": "My clan only",
           "visibilite": "Visible to", "au_nom": "Post as the clan", "publier": "Post",
           "commentaires": "Comments", "envoyer": "Send", "supprimer": "Delete", "vide": "Nothing yet.",
           "general": "General", "clan": "My clan", "prive": "Private", "avec": "Chat with",
           "message": "Your message", "err_photo": "Photo rejected (PNG, JPEG or WEBP, 3 MB max)."},
    "ar": {"titre": "المجتمع", "fil": "المنشورات", "chat": "الدردشة", "ecrire": "ما الجديد؟",
           "photo": "أضف صورة", "public": "الجميع", "mon_clan": "عشيرتي فقط",
           "visibilite": "مرئي لـ", "au_nom": "انشر باسم العشيرة", "publier": "نشر",
           "commentaires": "التعليقات", "envoyer": "إرسال", "supprimer": "حذف", "vide": "لا شيء بعد.",
           "general": "عام", "clan": "عشيرتي", "prive": "خاص", "avec": "تحدث مع",
           "message": "رسالتك", "err_photo": "الصورة مرفوضة (PNG أو JPEG أو WEBP، 3 ميغا كحد أقصى)."},
}


def _sql(requete: str, args=()):
    with closing(sqlite3.connect(DB_PATH, timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(requete, args).fetchall()
        conn.commit()
    return rows


def _init():
    _sql("CREATE TABLE IF NOT EXISTS posts (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, "
         "username TEXT NOT NULL, clan_id INTEGER, au_nom INTEGER, texte TEXT NOT NULL, photo TEXT, t REAL NOT NULL)")
    _sql("CREATE TABLE IF NOT EXISTS post_reactions (post_id INTEGER, user_id INTEGER, emoji TEXT, "
         "PRIMARY KEY (post_id, user_id))")
    _sql("CREATE TABLE IF NOT EXISTS post_comments (id INTEGER PRIMARY KEY AUTOINCREMENT, post_id INTEGER, "
         "username TEXT, texte TEXT, t REAL)")
    _sql("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, salon TEXT NOT NULL, "
         "username TEXT NOT NULL, texte TEXT NOT NULL, t REAL NOT NULL)")
    _sql("CREATE INDEX IF NOT EXISTS idx_messages ON messages (salon, id)")


def _texte(t: str) -> str:
    """Texte d'un joueur rendu inoffensif (ni HTML ni Markdown interprété), lignes conservées."""
    sur = html.escape(t)
    for signe in "\\`*_[]$~|:":                             # signes que Markdown interpréterait
        sur = sur.replace(signe, f"&#{ord(signe)};")
    return sur.replace("\r", "").replace("\n", "<br>")


def _entete(username: str, quand: float, avatar_clan=None, nom_clan=None) -> None:
    image = clans.logo(avatar_clan, 40) if nom_clan else avatar_html(get_avatar(username), username, 40)
    nom = f"{nom_clan} ({username})" if nom_clan else username
    st.markdown(f'<div style="display:flex;gap:.6rem;align-items:center">{image}<div><b>{html.escape(nom)}</b><br>'
                f'<small>{time.strftime("%d/%m %H:%M", time.gmtime(quand + 3600))}</small></div></div>',
                unsafe_allow_html=True)


def _photo(octets: bytes):
    """Ré-encode la photo (900 px max, JPEG) ; None si elle est refusée."""
    if len(octets) > MAX_PHOTO:
        return None
    try:
        img = Image.open(io.BytesIO(octets))
        if img.format not in ("PNG", "JPEG", "WEBP") or img.width * img.height > MAX_PIXELS:
            return None
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((900, 900))
        sortie = io.BytesIO()
        img.save(sortie, "JPEG", quality=80)
    except Exception:
        return None
    return "data:image/jpeg;base64," + base64.b64encode(sortie.getvalue()).decode()


def _visible(post_id: int, clan_id) -> bool:
    """Un joueur ne peut agir que sur une publication publique ou de son clan."""
    return bool(_sql("SELECT 1 FROM posts WHERE id = ? AND (clan_id IS NULL OR au_nom = 1 OR clan_id = ?)",
                     (post_id, clan_id)))


def reagir(post_id: int, user_id: int, clan_id, emoji: str) -> None:
    if emoji not in REACTIONS or not _visible(post_id, clan_id):
        return
    actuel = _sql("SELECT emoji FROM post_reactions WHERE post_id = ? AND user_id = ?", (post_id, user_id))
    if actuel and actuel[0]["emoji"] == emoji:             # second clic : on retire la réaction
        _sql("DELETE FROM post_reactions WHERE post_id = ? AND user_id = ?", (post_id, user_id))
    else:
        _sql("INSERT OR REPLACE INTO post_reactions VALUES (?, ?, ?)", (post_id, user_id, emoji))


def supprimer(post_id: int, user_id: int, admin: bool) -> None:
    if _sql("SELECT 1 FROM posts WHERE id = ? AND (user_id = ? OR ?)", (post_id, user_id, admin)):
        for table, colonne in (("posts", "id"), ("post_reactions", "post_id"), ("post_comments", "post_id")):
            _sql(f"DELETE FROM {table} WHERE {colonne} = ?", (post_id,))


def _nouveau_post(user: dict, uid: int, clan, tx: dict) -> None:
    with st.form("social_post", clear_on_submit=True):
        texte = st.text_area(tx["ecrire"], max_chars=MAX_POST)
        fichier = st.file_uploader(tx["photo"], type=["png", "jpg", "jpeg", "webp"])
        prive, au_nom = False, False
        if clan:
            prive = st.radio(tx["visibilite"], (False, True), horizontal=True,
                             format_func=lambda p: tx["mon_clan"] if p else tx["public"])
            if clans.chef(clan[0]) == uid:
                au_nom = st.checkbox(tx["au_nom"])
        if st.form_submit_button(tx["publier"]):
            photo = _photo(fichier.getvalue()) if fichier else None
            if fichier and not photo:
                st.error(tx["err_photo"])
            elif texte.strip() or photo:
                # publication de clan visible par tous : clan_id rempli et au_nom = 1
                au_nom = au_nom and not prive
                _sql("INSERT INTO posts (user_id, username, clan_id, au_nom, texte, photo, t) VALUES (?,?,?,?,?,?,?)",
                     (uid, user["username"], clan[0] if clan and (prive or au_nom) else None, int(au_nom),
                      texte.strip(), photo, time.time()))


def _fil(user: dict, uid: int, clan, tx: dict) -> None:
    _nouveau_post(user, uid, clan, tx)
    cid = clan[0] if clan else None
    admin = get_user_role(user["username"]) == ROLE_ADMIN
    posts = _sql("SELECT * FROM posts WHERE clan_id IS NULL OR au_nom = 1 OR clan_id = ? ORDER BY id DESC LIMIT 20",
                 (cid,))
    if not posts:
        st.info(tx["vide"])
    for p in posts:
        with st.container(border=True):
            infos = _sql("SELECT name, emblem FROM clans WHERE id = ?", (p["clan_id"],)) if p["au_nom"] else []
            _entete(p["username"], p["t"], *((infos[0]["emblem"], infos[0]["name"]) if infos else ()))
            st.markdown(f'<div>{_texte(p["texte"])}</div>', unsafe_allow_html=True)
            if p["photo"]:
                st.markdown(f'<img src="{p["photo"]}" style="max-width:100%;border-radius:10px">',
                            unsafe_allow_html=True)
            nombres = dict((r[0], r[1]) for r in _sql(
                "SELECT emoji, COUNT(*) FROM post_reactions WHERE post_id = ? GROUP BY emoji", (p["id"],)))
            for colonne, emoji in zip(st.columns(len(REACTIONS)), REACTIONS):
                colonne.button(f"{emoji} {nombres.get(emoji, '')}", key=f"react_{p['id']}_{emoji}",
                               on_click=reagir, args=(p["id"], uid, cid, emoji))
            coms = _sql("SELECT username, texte FROM post_comments WHERE post_id = ? ORDER BY id", (p["id"],))
            with st.expander(f'💬 {tx["commentaires"]} ({len(coms)})'):
                for c in coms[-30:]:
                    st.markdown(f'<div><b>{html.escape(c["username"])}</b> : {_texte(c["texte"])}</div>',
                                unsafe_allow_html=True)
                with st.form(f"com_{p['id']}", clear_on_submit=True):
                    com = st.text_input(tx["message"], max_chars=MAX_MSG)
                    if st.form_submit_button(tx["envoyer"]) and com.strip() and _visible(p["id"], cid):
                        _sql("INSERT INTO post_comments (post_id, username, texte, t) VALUES (?,?,?,?)",
                             (p["id"], user["username"], com.strip(), time.time()))
                        st.rerun()
            if p["user_id"] == uid or admin:
                st.button(f'🗑️ {tx["supprimer"]}', key=f"del_{p['id']}", on_click=supprimer, args=(p["id"], uid, admin))


@st.fragment(run_every=3)
def _messages(salon: str, moi: str, vide: str) -> None:
    lignes = _sql("SELECT username, texte, t FROM messages WHERE salon = ? ORDER BY id DESC LIMIT 50", (salon,))
    with st.container(height=380):
        if not lignes:
            st.caption(vide)
        for m in reversed(lignes):
            with st.chat_message("user" if m["username"] == moi else "assistant",
                                 avatar="🟢" if m["username"] == moi else "👤"):
                st.markdown(f'<div><b>{html.escape(m["username"])}</b> <small>'
                            f'{time.strftime("%H:%M", time.gmtime(m["t"] + 3600))}</small><br>{_texte(m["texte"])}</div>',
                            unsafe_allow_html=True)


def _chat(user: dict, uid: int, clan, tx: dict) -> None:
    genres = ["general"] + (["clan"] if clan else []) + ["prive"]
    genre = st.radio(tx["chat"], genres, format_func=tx.get, horizontal=True, label_visibility="collapsed")
    if genre == "general":
        salon = "general"
    elif genre == "clan":
        salon = f"clan:{clan[0]}"
    else:
        autres = {r["id"]: r["username"] for r in
                  _sql("SELECT id, username FROM users WHERE id != ? ORDER BY username", (uid,))}
        if not autres:
            st.info(tx["vide"])
            return
        cible = st.selectbox(tx["avec"], list(autres), format_func=autres.get)
        salon = "prive:{}:{}".format(*sorted((uid, cible)))      # visible par ces deux joueurs seulement
    _messages(salon, user["username"], tx["vide"])
    with st.form(f"chat_{salon}", clear_on_submit=True):
        texte = st.text_input(tx["message"], max_chars=MAX_MSG)
        if st.form_submit_button(tx["envoyer"]) and texte.strip():
            _sql("INSERT INTO messages (salon, username, texte, t) VALUES (?,?,?,?)",
                 (salon, user["username"], texte.strip(), time.time()))
            st.rerun()


def social_page(user: dict) -> None:
    _init()
    tx = TXT.get(get_lang(), TXT["fr"])
    uid = get_user_id(user["username"])
    clan = clans.mon_clan(uid)
    st.title(tx["titre"])
    fil, chat = st.tabs([f'📰 {tx["fil"]}', f'💬 {tx["chat"]}'])
    with fil:
        _fil(user, uid, clan, tx)
    with chat:
        _chat(user, uid, clan, tx)