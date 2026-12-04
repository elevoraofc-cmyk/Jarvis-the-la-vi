#youtube_video.py
import json
import re
import sys
import time
import subprocess
import shutil
import threading
from pathlib import Path
from datetime import datetime
from urllib.parse import quote_plus

try:
    import pyautogui
    _PYAUTOGUI = True
except ImportError:
    _PYAUTOGUI = False

try:
    import numpy as np
    _NUMPY = True
except ImportError:
    _NUMPY = False

try:
    import requests
    _REQUESTS_OK = True
except ImportError:
    _REQUESTS_OK = False

try:
    from youtube_transcript_api import YouTubeTranscriptApi
    _TRANSCRIPT_OK = True
except ImportError:
    _TRANSCRIPT_OK = False

from config import get_os, is_windows, is_mac, is_linux


def _get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR        = _get_base_dir()
API_CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.5",
    "Cookie": "CONSENT=YES+1; SOCS=CAI",
}

_YT_VIDEO_FILTER = "EgIQAQ%3D%3D"


def _get_api_key() -> str:
    with open(API_CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)["gemini_api_key"]


def _open_url(url: str, browser: str = "") -> str:
    """Abre o endereço no navegador pedido (Opera GX por padrão).
    Devolve o nome do navegador usado (ou um aviso, se o pedido não foi achado)."""
    try:
        if is_windows():
            from core import navegador
            return navegador.abrir_url(url, browser, tocar_sozinho=True)
    except Exception as e:
        print(f"[YouTube] navegador preferido falhou, usando o padrão: {e}")
    try:
        if is_mac():
            subprocess.Popen(["open", url])
        elif is_linux():
            subprocess.Popen(["xdg-open", url])
        else:
            subprocess.Popen(["cmd", "/c", "start", "", url], shell=False)
    except Exception as e:
        print(f"[YouTube] ⚠️ open_url failed: {e}")
    return "navegador padrão"


# ── Achar o vídeo certo ──────────────────────────────────────────────────────
# Antes só se raspava o HTML da busca do YouTube. Quando isso falhava (página de
# consentimento, HTML mudou, sem internet por um instante) o Jarvis caía na
# página de RESULTADOS — "só pesquisa e não toca". Agora o yt-dlp (que já é
# dependência do projeto) busca primeiro; a raspagem fica como segunda chance;
# a página de resultados é só o último recurso.

def _yt_search_ytdlp(query: str) -> str | None:
    try:
        import yt_dlp
    except Exception:
        return None
    opts = {"quiet": True, "no_warnings": True, "skip_download": True,
            "extract_flat": True, "socket_timeout": 10, "noplaylist": True}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"ytsearch8:{query}", download=False) or {}
        entries = [e for e in (info.get("entries") or []) if e]
        ruim = ("/shorts/",)
        melhores = []
        for e in entries:
            vid = e.get("id") or _extract_video_id(e.get("url") or "")
            if not vid or len(vid) != 11:
                continue
            url = e.get("url") or ""
            if any(r in url for r in ruim):
                continue
            dur = e.get("duration")
            live = e.get("live_status") in ("is_live", "is_upcoming")
            if live:
                continue
            # 1ª opção: vídeo/música de duração normal (acima de 60 s)
            if dur is None or dur >= 60:
                melhores.append(vid)
        if melhores:
            return f"https://www.youtube.com/watch?v={melhores[0]}"
        for e in entries:
            vid = e.get("id") or ""
            if len(vid) == 11:
                return f"https://www.youtube.com/watch?v={vid}"
    except Exception as e:
        print(f"[YouTube] ⚠️ yt-dlp search failed: {e}")
    return None


def _scrape_first_video_url(query: str) -> str | None:

    if not _REQUESTS_OK:
        return None

    search_url = (
        f"https://www.youtube.com/results"
        f"?search_query={quote_plus(query)}"
        f"&sp={_YT_VIDEO_FILTER}"
    )

    try:
        r    = requests.get(search_url, headers=HEADERS, timeout=10)
        html = r.text

        video_ids = re.findall(r'"videoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})"', html) \
            or re.findall(r'"videoId":"([A-Za-z0-9_-]{11})"', html)

        seen = set()
        for vid in video_ids:
            if vid in seen:
                continue
            seen.add(vid)

            if f'/shorts/{vid}' in html:
                continue
            return f"https://www.youtube.com/watch?v={vid}"

    except Exception as e:
        print(f"[YouTube] ⚠️ scrape_first_video_url failed: {e}")

    return None

def _extract_video_id(url: str) -> str | None:
    match = re.search(
        r"(?:v=|\/v\/|youtu\.be\/|\/embed\/|\/shorts\/)([A-Za-z0-9_-]{11})", url
    )
    return match.group(1) if match else None


def _is_valid_youtube_url(url: str) -> bool:
    return bool(re.search(r"(youtube\.com|youtu\.be)", url or ""))


def _ask_for_url(prompt_text: str = "YouTube video URL:") -> str | None:
    try:
        import tkinter as tk
        from tkinter import simpledialog

        root = tk._default_root
        if root is None:
            root = tk.Tk()
            root.withdraw()

        url = simpledialog.askstring("J.A.R.V.I.S", prompt_text, parent=root)
        return url.strip() if url else None
    except Exception as e:
        print(f"[YouTube] ⚠️ URL dialog failed: {e}")
        return None


def _get_transcript(video_id: str) -> str | None:
    if not _TRANSCRIPT_OK:
        return None
    try:
        transcript_list = YouTubeTranscriptApi.list_transcripts(video_id)
        transcript      = None

        lang_priority = ["en", "tr", "de", "fr", "es", "it", "pt", "ru", "ja", "ko", "ar", "zh"]

        try:
            transcript = transcript_list.find_manually_created_transcript(lang_priority)
        except Exception:
            pass

        if transcript is None:
            try:
                transcript = transcript_list.find_generated_transcript(lang_priority)
            except Exception:
                for t in transcript_list:
                    transcript = t
                    break

        if transcript is None:
            return None

        fetched = transcript.fetch()
        return " ".join(entry["text"] for entry in fetched)

    except Exception as e:
        print(f"[YouTube] ⚠️ Transcript fetch failed: {e}")
        return None


def _summarize_with_gemini(transcript: str, video_url: str) -> str:
    from google.genai import types
    from core import gemini

    max_chars = 80000
    truncated = transcript[:max_chars] + ("..." if len(transcript) > max_chars else "")
    # A whole transcript can be 80k characters, hence the long deadline — but a
    # deadline there is, and the ladder in core/gemini.py picks the model.
    response = gemini.call(
        f"Please summarize this YouTube video transcript:\n\n{truncated}",
        tier=gemini.SMART,
        timeout_ms=60_000,
        config=types.GenerateContentConfig(
            system_instruction=(
                "You are JARVIS, an AI assistant. "
                "Summarize YouTube video transcripts clearly and concisely. "
                "Structure: 1-sentence overview, then 3-5 key points. "
                "Be direct. Address the user as 'sir'. "
                "Match the language of the transcript."
            )
        )
    )
    if response is None:
        return "I couldn't reach Gemini to summarise that transcript, sir."
    return (response.text or "").strip()


def _save_summary(content: str, video_url: str) -> str:
    ts       = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"youtube_summary_{ts}.txt"
    desktop  = Path.home() / "Desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    filepath = desktop / filename

    header = (
        f"JARVIS — YouTube Summary\n"
        f"{'─' * 50}\n"
        f"URL    : {video_url}\n"
        f"Date   : {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        f"{'─' * 50}\n\n"
    )
    filepath.write_text(header + content, encoding="utf-8")

    try:
        if is_windows():
            subprocess.Popen(["notepad.exe", str(filepath)])
        elif is_mac():
            subprocess.Popen(["open", "-t", str(filepath)])
        else:
            subprocess.Popen(["xdg-open", str(filepath)])
    except Exception as e:
        print(f"[YouTube] ⚠️ Could not open text editor: {e}")

    return str(filepath)


def _scrape_video_info(video_id: str) -> dict:
    if not _REQUESTS_OK:
        return {}
    url = f"https://www.youtube.com/watch?v={video_id}"
    try:
        r    = requests.get(url, headers=HEADERS, timeout=12)
        html = r.text
        info = {}

        for key, pattern in [
            ("title",    r'"title":\{"runs":\[\{"text":"([^"]+)"'),
            ("channel",  r'"ownerChannelName":"([^"]+)"'),
            ("views",    r'"viewCount":"(\d+)"'),
            ("duration", r'"lengthSeconds":"(\d+)"'),
            ("likes",    r'"label":"([0-9,]+ likes)"'),
        ]:
            match = re.search(pattern, html)
            if match:
                raw = match.group(1)
                if key == "views":
                    info[key] = f"{int(raw):,}"
                elif key == "duration":
                    secs = int(raw)
                    info[key] = f"{secs // 60}:{secs % 60:02d}"
                else:
                    info[key] = raw

        return info
    except Exception as e:
        print(f"[YouTube] ⚠️ Info scrape failed: {e}")
        return {}


def _scrape_trending(region: str = "TR", max_results: int = 8) -> list[dict]:
    if not _REQUESTS_OK:
        return []
    url = f"https://www.youtube.com/feed/trending?gl={region.upper()}"
    try:
        r    = requests.get(url, headers=HEADERS, timeout=12)
        html = r.text

        titles   = re.findall(r'"title":\{"runs":\[\{"text":"([^"]+)"\}\]', html)
        channels = re.findall(r'"ownerText":\{"runs":\[\{"text":"([^"]+)"', html)

        results, seen = [], set()
        for i, title in enumerate(titles):
            if title in seen or len(title) < 5:
                continue
            seen.add(title)
            channel = channels[i] if i < len(channels) else "Unknown"
            results.append({"rank": len(results) + 1, "title": title, "channel": channel})
            if len(results) >= max_results:
                break

        return results
    except Exception as e:
        print(f"[YouTube] ⚠️ Trending scrape failed: {e}")
        return []

def _handle_play(parameters: dict, player) -> str:
    query = parameters.get("query", "").strip()
    browser = (parameters.get("browser") or "").strip()
    if not query:
        return "Please tell me what you'd like to watch, sir."

    if player:
        player.write_log(f"[YouTube] Searching: {query}")

    print(f"[YouTube] 🔍 Looking for: {query}")

    # Se o pedido já é um link do YouTube, usa direto.
    video_url = query if (_is_valid_youtube_url(query) and _extract_video_id(query)) else None
    if not video_url:
        video_url = _yt_search_ytdlp(query) or _scrape_first_video_url(query)

    if video_url:
        vid = _extract_video_id(video_url)
        # URL limpa: o "&autoplay=1" não faz nada numa página de vídeo do YouTube.
        clean = f"https://www.youtube.com/watch?v={vid}" if vid else video_url
        print(f"[YouTube] ▶️ Opening: {clean}")
        usado = _open_url(clean, browser)
        threading.Thread(target=_ensure_playing, args=(player, browser, usado),
                         daemon=True, name="yt-ensure-playing").start()
        return (f"Opened the video for '{query}' in {usado} and it should start on its own; "
                f"I am checking that it really is playing. Tell the user in one short sentence.")

    print("[YouTube] ⚠️ Could not find a video, opening filtered search page")
    fallback_url = (
        f"https://www.youtube.com/results"
        f"?search_query={quote_plus(query)}"
        f"&sp={_YT_VIDEO_FILTER}"
    )
    usado = _open_url(fallback_url, browser)
    return (f"I could not pick a video automatically (no internet or YouTube did not "
            f"answer), so I opened the YouTube search for '{query}' in {usado}. "
            f"Tell the user honestly that it is NOT playing yet.")


# ── Conferir se começou a tocar ──────────────────────────────────────────────

def _audio_ativo(proc_nome: str) -> bool | None:
    """True/False: o navegador está com áudio saindo? None = não deu para saber."""
    if not is_windows():
        return None
    try:
        import comtypes
        comtypes.CoInitialize()
    except Exception:
        pass
    try:
        from pycaw.pycaw import AudioUtilities
        for sess in AudioUtilities.GetAllSessions():
            p = getattr(sess, "Process", None)
            try:
                nome = p.name().lower() if p else ""
            except Exception:
                nome = ""
            if nome == proc_nome.lower() and getattr(sess, "State", 0) == 1:
                return True
        return False
    except Exception as e:
        print(f"[YouTube] verificação de áudio indisponível: {e}")
        return None


def _janela_do_navegador_em_primeiro_plano(proc_nome: str) -> bool:
    try:
        import win32gui, win32process, psutil
        hwnd = win32gui.GetForegroundWindow()
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        return psutil.Process(pid).name().lower() == proc_nome.lower()
    except Exception:
        return False


def _trazer_navegador_para_frente(proc_nome: str) -> None:
    try:
        import win32gui, win32process, win32con, psutil
        alvo = []

        def _cb(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return
            titulo = win32gui.GetWindowText(hwnd)
            if "youtube" not in titulo.lower():
                return
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            try:
                if psutil.Process(pid).name().lower() == proc_nome.lower():
                    alvo.append(hwnd)
            except Exception:
                pass

        win32gui.EnumWindows(_cb, None)
        if alvo:
            win32gui.ShowWindow(alvo[0], win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(alvo[0])
    except Exception as e:
        print(f"[YouTube] não consegui trazer a janela para frente: {e}")


def _ensure_playing(player, browser: str, usado: str) -> None:
    """Dá até ~25 s para o vídeo começar sozinho. Se o navegador bloqueou o
    autoplay (vídeo parado, esperando um clique), aperta o play. Nunca aperta se
    o áudio já estiver saindo, para não PAUSAR uma música que já toca."""
    if not is_windows():
        return
    try:
        from core import navegador
        k = navegador.chave(usado) or navegador.chave(browser) or "operagx"
        proc = navegador.PROCESSO.get(k, "opera.exe")

        # 1) espera a página carregar e o vídeo começar sozinho
        time.sleep(6)
        for _ in range(8):
            ativo = _audio_ativo(proc)
            if ativo:
                print("[YouTube] ✅ tocando")
                return
            if ativo is None:
                return          # sem como verificar: não arrisca apertar nada
            time.sleep(1)

        # 2) não está tocando: o autoplay foi bloqueado. Aperta o play.
        print("[YouTube] ⚠️ vídeo aberto mas parado — apertando play")
        _trazer_navegador_para_frente(proc)
        time.sleep(0.6)
        if _PYAUTOGUI:
            if _janela_do_navegador_em_primeiro_plano(proc):
                pyautogui.press("k")          # atalho do play/pause do YouTube
            else:
                pyautogui.press("playpause")  # tecla de mídia, não digita em lugar nenhum
        time.sleep(3)
        if _audio_ativo(proc):
            print("[YouTube] ✅ tocando depois de apertar play")
            return
        if player and hasattr(player, "request_say"):
            player.request_say(
                "Tell the user, in one short sentence in their own language: the video "
                "is open in the browser but I could not start the playback; they only "
                "need to press play.")
    except Exception as e:
        print(f"[YouTube] _ensure_playing falhou: {e}")


def _handle_summarize(parameters: dict, player, speak) -> str:
    if not _TRANSCRIPT_OK:
        return "youtube-transcript-api is not installed. Run: pip install youtube-transcript-api"

    url = _ask_for_url("Please paste the YouTube video URL:")
    if not url:
        return "No URL provided, sir. Summary cancelled."
    if not _is_valid_youtube_url(url):
        return "That doesn't appear to be a valid YouTube URL, sir."

    video_id = _extract_video_id(url)
    if not video_id:
        return "Could not extract video ID from that URL, sir."

    if player:
        player.write_log(f"[YouTube] Summarizing: {url}")
    if speak:
        speak("Fetching the transcript now, sir. One moment.")

    transcript = _get_transcript(video_id)
    if not transcript:
        return "I couldn't retrieve a transcript for that video, sir."

    if speak:
        speak("Transcript retrieved. Generating summary now.")

    try:
        summary = _summarize_with_gemini(transcript, url)
    except Exception as e:
        return f"Summary generation failed, sir: {e}"

    if speak:
        speak(summary)

    if parameters.get("save", False):
        saved_path = _save_summary(summary, url)
        return f"Summary complete and saved to Desktop: {saved_path}"

    return summary


def _handle_get_info(parameters: dict, player, speak) -> str:
    url = parameters.get("url", "").strip()
    if not url:
        url = _ask_for_url("Please paste the YouTube video URL:")
    if not url or not _is_valid_youtube_url(url):
        return "Please provide a valid YouTube URL, sir."

    video_id = _extract_video_id(url)
    if not video_id:
        return "Could not extract video ID, sir."

    if player:
        player.write_log(f"[YouTube] Getting info: {url}")

    info = _scrape_video_info(video_id)
    if not info:
        return "Could not retrieve video information, sir."

    lines = [
        f"{key.capitalize()}: {info[key]}"
        for key in ("title", "channel", "views", "duration", "likes")
        if key in info
    ]
    result = "\n".join(lines)

    if speak:
        speak(f"Here's the video info, sir. {result.replace(chr(10), '. ')}")

    return result


def _handle_trending(parameters: dict, player, speak) -> str:
    region = parameters.get("region", "TR").upper()

    if player:
        player.write_log(f"[YouTube] Trending: {region}")

    trending = _scrape_trending(region=region, max_results=8)
    if not trending:
        return f"Could not fetch trending videos for region {region}, sir."

    lines  = [f"Top trending videos in {region}:"]
    lines += [f"{v['rank']}. {v['title']} — {v['channel']}" for v in trending]
    result = "\n".join(lines)

    if speak:
        top3   = trending[:3]
        spoken = "Here are the top trending videos, sir. " + ". ".join(
            f"Number {v['rank']}: {v['title']} by {v['channel']}" for v in top3
        )
        speak(spoken)

    return result

_ACTION_MAP = {
    "play":      _handle_play,
    "summarize": _handle_summarize,
    "get_info":  _handle_get_info,
    "trending":  _handle_trending,
}


def youtube_video(
    parameters:     dict,
    response=None,
    player=None,
    session_memory=None,
    speak=None,
) -> str:
    params = parameters or {}
    action = params.get("action", "play").lower().strip()

    if player:
        player.write_log(f"[YouTube] Action: {action}")
    print(f"[YouTube] ▶️  Action: {action}  Params: {params}")

    handler = _ACTION_MAP.get(action)
    if handler is None:
        return (
            f"Unknown YouTube action: '{action}'. "
            "Available: play, summarize, get_info, trending."
        )

    try:
        if action == "play":
            return handler(params, player) or "Done."
        return handler(params, player, speak) or "Done."
    except Exception as e:
        print(f"[YouTube] ❌ Error in {action}: {e}")
        return f"YouTube {action} failed, sir: {e}"


# ── Tool declaration (auto-discovered by core/action_loader.py) ──────────────
TOOL = {
    "name": "youtube_video",
    "description": "Controls YouTube. Use this to PLAY any song, music, clip or video the user asks for ('toca X', 'coloca X', 'quero ouvir X', 'play X'): it finds the right video and opens it ALREADY PLAYING in the user's browser (Opera GX by default, or the one named in 'browser'). Also: summarize a video, get video info, show trending videos.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "play | summarize | get_info | trending (default: play)"
            },
            "query": {
                "type": "STRING",
                "description": "Song / video name for play (e.g. 'Imagine Dragons Believer'), or a YouTube link"
            },
            "browser": {
                "type": "STRING",
                "description": "Optional, for play: opera gx | chrome | opera | edge | firefox | brave. Pass it only when the user names a browser; otherwise leave empty (Opera GX is used)."
            },
            "save": {
                "type": "BOOLEAN",
                "description": "Save summary to Notepad (summarize only)"
            },
            "region": {
                "type": "STRING",
                "description": "Country code for trending e.g. TR, US"
            },
            "url": {
                "type": "STRING",
                "description": "Video URL for get_info action"
            }
        },
        "required": []
    },
    "handler": youtube_video,
}
