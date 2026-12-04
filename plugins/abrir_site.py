"""
Abre um site (ou uma pesquisa) no navegador que o usuário usa (Opera GX por padrão).

  "abre o YouTube"            -> https://www.youtube.com no Opera GX
  "abre o github no chrome"   -> no Chrome
  "pesquisa receita de bolo"  -> pesquisa no Google
Para TOCAR uma música/vídeo use a ferramenta youtube_video (action=play).
"""
from __future__ import annotations

import re
from urllib.parse import quote_plus

from core import navegador

_ATALHOS = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com",
    "gmail": "https://mail.google.com", "agenda": "https://calendar.google.com",
    "drive": "https://drive.google.com", "github": "https://github.com",
    "whatsapp": "https://web.whatsapp.com", "instagram": "https://www.instagram.com",
    "facebook": "https://www.facebook.com", "twitter": "https://x.com",
    "x": "https://x.com", "netflix": "https://www.netflix.com",
    "spotify": "https://open.spotify.com", "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai", "twitch": "https://www.twitch.tv",
}

PLUGIN = {
    "name": "abrir_site",
    "description": (
        "Opens a website or a web search in the user's real browser (Opera GX by "
        "default, or the one named: Chrome, Edge, Firefox, Brave, Opera). Use for "
        "'abre o youtube', 'abre o github no chrome', 'pesquisa X no google'. "
        "To PLAY a song or video use youtube_video (action=play) instead. To open a "
        "program that is not a website use open_app."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "site": {"type": "STRING", "description": "Site name or address (youtube, github.com, https://...)"},
            "busca": {"type": "STRING", "description": "Text to search on Google instead of opening a site"},
            "navegador": {"type": "STRING", "description": "Optional: opera gx, chrome, edge, firefox, brave"},
        },
        "required": [],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        site = str(parameters.get("site") or "").strip()
        busca = str(parameters.get("busca") or "").strip()
        nav = str(parameters.get("navegador") or "").strip()
        if busca:
            url = "https://www.google.com/search?q=" + quote_plus(busca)
        elif site:
            k = site.lower().strip()
            if k in _ATALHOS:
                url = _ATALHOS[k]
            elif re.match(r"^https?://", k):
                url = site
            elif "." in k and " " not in k:
                url = "https://" + site
            else:
                url = "https://www.google.com/search?q=" + quote_plus(site)
        else:
            return "Qual site o senhor quer abrir?"
        usado = navegador.abrir_url(url, nav)
        if player:
            try:
                player.write_log(f"JARVIS: abri {url} ({usado})")
            except Exception:
                pass
        return f"Abri {url} no {usado}."
    except Exception as e:
        return f"Não consegui abrir o site: {e}"
