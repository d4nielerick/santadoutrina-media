from flask import Flask, jsonify, render_template_string, request
import os, subprocess, threading, uuid, re, requests, shutil, time
from datetime import datetime

app = Flask(__name__)

HOT_DIR = "/media/movies"
TV_DIR = "/media/tv"
COLD_REMOTE = "gdrive:media/movies"

RADARR_URL = "http://radarr:7878"
SONARR_URL = "http://sonarr:8989"
JELLYFIN_URL = "http://jellyfin:8096"
QBIT_URL = "http://qbittorrent:8080"
PROWLARR_URL = "http://prowlarr:9696"
RD_API = "https://api.real-debrid.com/rest/1.0"
TMDB_API = "https://api.themoviedb.org/3"

RADARR_KEY = os.environ.get("RADARR_KEY", "")
SONARR_KEY = os.environ.get("SONARR_KEY", "")
JELLYFIN_KEY = os.environ.get("JELLYFIN_KEY", "")
PROWLARR_KEY = os.environ.get("PROWLARR_KEY", "")
TMDB_TOKEN = os.environ.get("TMDB_TOKEN", "")
RD_TOKEN = os.environ.get("RD_TOKEN", "")

jobs = {}

def run_job(job_id, action, name):
    src = f"{HOT_DIR}/{name}" if action == "archive" else f"{COLD_REMOTE}/{name}"
    dst = f"{COLD_REMOTE}/{name}" if action == "archive" else f"{HOT_DIR}/{name}"
    cmd = ["rclone", "move" if action == "archive" else "copy", src, dst,
           "--stats=2s", "--stats-one-line", "--stats-log-level", "NOTICE", "-v"]
    jobs[job_id] = {"status": "running", "action": action, "name": name,
                    "log": "", "percent": 0, "speed": "", "eta": "", "transferred": ""}
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        for line in proc.stdout:
            line = line.strip()
            if not line: continue
            jobs[job_id]["log"] = line
            m = re.search(r"(\d+(?:\.\d+)?)\s*%", line)
            if m: jobs[job_id]["percent"] = int(float(m.group(1)))
            t = re.search(r"Transferred:\s*([\d.]+\s*\w+\s*/\s*[\d.]+\s*\w+)", line)
            if t: jobs[job_id]["transferred"] = t.group(1).strip()
            s = re.search(r",\s*([\d.]+\s*\w+/s)", line)
            if s: jobs[job_id]["speed"] = s.group(1).strip()
            e = re.search(r"ETA\s+(\S+)", line)
            if e: jobs[job_id]["eta"] = e.group(1).strip()
        proc.wait()
        jobs[job_id]["status"] = "done" if proc.returncode == 0 else "error"
        if proc.returncode == 0: jobs[job_id]["percent"] = 100
    except Exception as e:
        jobs[job_id]["status"] = "error"
        jobs[job_id]["log"] = str(e)

def safe_get(url, **kwargs):
    try: return requests.get(url, timeout=8, **kwargs).json()
    except: return None

def tmdb_headers():
    return {"Authorization": f"Bearer {TMDB_TOKEN}", "accept": "application/json"}

@app.route("/")
def index(): return render_template_string(HTML)

@app.route("/api/stats")
def stats():
    movies_count = len([d for d in os.listdir(HOT_DIR) if os.path.isdir(f"{HOT_DIR}/{d}")]) if os.path.exists(HOT_DIR) else 0
    series_count = len([d for d in os.listdir(TV_DIR) if os.path.isdir(f"{TV_DIR}/{d}")]) if os.path.exists(TV_DIR) else 0
    try:
        cold_out = subprocess.check_output(["rclone", "lsf", COLD_REMOTE, "--dirs-only"], text=True, timeout=10)
        cold_count = len([d for d in cold_out.strip().split("\n") if d])
    except: cold_count = 0
    total, used, free = shutil.disk_usage("/media")
    qbit_dl = 0
    try:
        s = requests.get(f"{QBIT_URL}/api/v2/sync/maindata", timeout=3).json()
        qbit_dl = sum(1 for t in s.get("torrents", {}).values() if t.get("state") in ["downloading","stalledDL","metaDL","queuedDL"])
    except: pass
    return jsonify({
        "movies": movies_count, "series": series_count, "cold": cold_count,
        "downloads": qbit_dl,
        "disk_used_gb": round(used/1e9, 1), "disk_total_gb": round(total/1e9, 1),
        "disk_percent": round(used/total*100, 1)
    })

@app.route("/api/activity")
def activity():
    events = []
    if RADARR_KEY:
        h = safe_get(f"{RADARR_URL}/api/v3/history?pageSize=10&sortKey=date&sortDirection=descending", headers={"X-Api-Key": RADARR_KEY})
        if h:
            for e in h.get("records", [])[:10]:
                events.append({"type":"radarr", "title": e.get("sourceTitle","")[:80], "event": e.get("eventType",""), "date": e.get("date","")})
    if SONARR_KEY:
        h = safe_get(f"{SONARR_URL}/api/v3/history?pageSize=10&sortKey=date&sortDirection=descending", headers={"X-Api-Key": SONARR_KEY})
        if h:
            for e in h.get("records", [])[:10]:
                events.append({"type":"sonarr", "title": e.get("sourceTitle","")[:80], "event": e.get("eventType",""), "date": e.get("date","")})
    events.sort(key=lambda x: x["date"], reverse=True)
    return jsonify(events[:15])

@app.route("/api/list")
def list_all():
    hot = sorted([d for d in os.listdir(HOT_DIR) if os.path.isdir(f"{HOT_DIR}/{d}")]) if os.path.exists(HOT_DIR) else []
    try:
        out = subprocess.check_output(["rclone", "lsf", COLD_REMOTE, "--dirs-only"], text=True, timeout=15)
        cold = sorted([d.rstrip("/") for d in out.strip().split("\n") if d])
    except: cold = []
    return jsonify({"hot": hot, "cold": cold})

@app.route("/api/action", methods=["POST"])
def action():
    data = request.json
    job_id = str(uuid.uuid4())
    threading.Thread(target=run_job, args=(job_id, data["action"], data["name"])).start()
    return jsonify({"job_id": job_id})

@app.route("/api/jobs")
def jobs_list(): return jsonify(jobs)

@app.route("/api/jobs/clear", methods=["POST"])
def clear_jobs():
    for k in list(jobs.keys()):
        if jobs[k]["status"] != "running": del jobs[k]
    return jsonify({"ok": True})

@app.route("/api/discover/<category>")
def discover(category):
    # Streaming providers no Brasil (TMDB IDs):
    # Netflix=8, Amazon Prime=119, Disney+=337, HBO Max=1899, Apple TV+=350, Paramount+=531, Globoplay=307, Star+=619
    base = f"{TMDB_API}"
    urls = {
        "trending-movies": f"{base}/trending/movie/week?language=pt-BR",
        "trending-tv": f"{base}/trending/tv/week?language=pt-BR",
        "popular-movies": f"{base}/movie/popular?language=pt-BR",
        "popular-tv": f"{base}/tv/popular?language=pt-BR",
        "top-movies": f"{base}/movie/top_rated?language=pt-BR",
        "top-tv": f"{base}/tv/top_rated?language=pt-BR",
        "now-playing": f"{base}/movie/now_playing?language=pt-BR&region=BR",
        "upcoming": f"{base}/movie/upcoming?language=pt-BR&region=BR",
        "netflix-movies": f"{base}/discover/movie?language=pt-BR&watch_region=BR&with_watch_providers=8&sort_by=popularity.desc",
        "netflix-tv": f"{base}/discover/tv?language=pt-BR&watch_region=BR&with_watch_providers=8&sort_by=popularity.desc",
        "prime-movies": f"{base}/discover/movie?language=pt-BR&watch_region=BR&with_watch_providers=119&sort_by=popularity.desc",
        "prime-tv": f"{base}/discover/tv?language=pt-BR&watch_region=BR&with_watch_providers=119&sort_by=popularity.desc",
        "disney-movies": f"{base}/discover/movie?language=pt-BR&watch_region=BR&with_watch_providers=337&sort_by=popularity.desc",
        "disney-tv": f"{base}/discover/tv?language=pt-BR&watch_region=BR&with_watch_providers=337&sort_by=popularity.desc",
        "hbo-movies": f"{base}/discover/movie?language=pt-BR&watch_region=BR&with_watch_providers=1899&sort_by=popularity.desc",
        "hbo-tv": f"{base}/discover/tv?language=pt-BR&watch_region=BR&with_watch_providers=1899&sort_by=popularity.desc",
        "appletv-movies": f"{base}/discover/movie?language=pt-BR&watch_region=BR&with_watch_providers=350&sort_by=popularity.desc",
        "appletv-tv": f"{base}/discover/tv?language=pt-BR&watch_region=BR&with_watch_providers=350&sort_by=popularity.desc",
        "globoplay-movies": f"{base}/discover/movie?language=pt-BR&watch_region=BR&with_watch_providers=307&sort_by=popularity.desc",
        "globoplay-tv": f"{base}/discover/tv?language=pt-BR&watch_region=BR&with_watch_providers=307&sort_by=popularity.desc",
        "br-movies": f"{base}/discover/movie?language=pt-BR&with_origin_country=BR&sort_by=popularity.desc",
        "anime": f"{base}/discover/tv?language=pt-BR&with_genres=16&with_keywords=210024&sort_by=popularity.desc",
    }
    if category not in urls: return jsonify({"error": "invalid"}), 400
    try:
        r = requests.get(urls[category], headers=tmdb_headers(), timeout=10)
        return jsonify(r.json())
    except Exception as e:
        return jsonify({"error": str(e), "results": []})

@app.route("/api/discover/search")
def discover_search():
    q = request.args.get("q", "").strip()
    if not q: return jsonify({"results": []})
    try:
        r = requests.get(f"{TMDB_API}/search/multi", headers=tmdb_headers(),
                        params={"query": q, "language": "pt-BR"}, timeout=10)
        data = r.json()
        data["results"] = [x for x in data.get("results", []) if x.get("media_type") in ["movie","tv"]]
        return jsonify(data)
    except Exception as e:
        return jsonify({"error": str(e), "results": []})

@app.route("/api/discover/details/<media_type>/<int:tmdb_id>")
def discover_details(media_type, tmdb_id):
    try:
        r = requests.get(f"{TMDB_API}/{media_type}/{tmdb_id}", headers=tmdb_headers(),
                        params={"language": "pt-BR", "append_to_response": "videos,external_ids"},
                        timeout=10)
        return jsonify(r.json())
    except Exception as e:
        return jsonify({"error": str(e)})

PT_BR_KEYWORDS = re.compile(r"\b(DUBLADO|DUAL[\s-]?AUDIO|DUAL|NACIONAL|PT[-\s]?BR|PT[-\s]?PT|BRAZUKAS?|BRAZILIAN|PORTUGUESE|MULTI[\s-]?\d?|TRILHA[\s-]?DUPLA)\b", re.I)
SUB_PT_KEYWORDS = re.compile(r"\b(LEGENDADO|LEGENDA[\s-]?PT|SUB(TITLES?)?[\s-]?PT|SUBPACK[\s-]?PT)\b", re.I)

NON_VIDEO_PATTERN = re.compile(
    r"\b(adobe|photoshop|illustrator|premiere\.?pro|after\.?effects|final\.?cut|davinci|"
    r"crack|keygen|x\.?force|patch\.?v?\d|installer|setup\.exe|"
    r"factorio|fitgirl|repack|reloaded|codex|skidrow|empress|tinyiso|3dm|cpy|"
    r"\.iso\b|\.dmg\b|\.exe\b|\.apk\b|\.epub|\.pdf|\.azw|\.mobi|\.cbr|\.cbz|"
    r"win\d{1,2}|macos|ubuntu|debian|kali|fedora)\b", re.I
)

@app.route("/api/releases")
def releases():
    q = request.args.get("q", "").strip()
    only_ptbr = request.args.get("ptbr", "0") == "1"
    if not q or not PROWLARR_KEY: return jsonify([])
    try:
        r = requests.get(f"{PROWLARR_URL}/api/v1/search",
                        headers={"X-Api-Key": PROWLARR_KEY},
                        params={"query": q, "type": "search", "limit": 80}, timeout=20)
        results = r.json() if r.status_code == 200 else []
        # Filtrar não-vídeo
        results = [x for x in results if not NON_VIDEO_PATTERN.search(x.get("title", ""))]
        # Tag each release with audio/sub info
        for rel in results:
            title = rel.get("title", "")
            indexer = rel.get("indexer", "").lower()
            has_dub = bool(PT_BR_KEYWORDS.search(title))
            has_sub = bool(SUB_PT_KEYWORDS.search(title))
            # BJ-Share is a PT-BR tracker, most content is PT-BR
            if "bj" in indexer or "bjshare" in indexer or "comando" in indexer or "torrentdosfilmes" in indexer:
                has_dub = has_dub or True
            rel["_audio_ptbr"] = has_dub
            rel["_sub_ptbr"] = has_sub or has_dub
        if only_ptbr:
            results = [r for r in results if r.get("_audio_ptbr") or r.get("_sub_ptbr")]
        results.sort(key=lambda x: (x.get("_audio_ptbr", False), x.get("seeders", 0)), reverse=True)
        return jsonify(results[:40])
    except Exception as e:
        return jsonify({"error": str(e)})

def _extract_magnet_or_torrent(url):
    """Follow redirects/fetch URL to extract actual magnet or torrent bytes."""
    if url.startswith("magnet:"):
        return ("magnet", url)
    # Follow redirect chain manually to capture magnet: scheme
    sess = requests.Session()
    sess.max_redirects = 5
    try:
        for _ in range(5):
            res = sess.get(url, timeout=12, allow_redirects=False, stream=True)
            if 300 <= res.status_code < 400:
                loc = res.headers.get("Location", "")
                if loc.startswith("magnet:"):
                    return ("magnet", loc)
                if loc:
                    url = loc
                    continue
                break
            if 200 <= res.status_code < 300:
                # Check content type
                ct = res.headers.get("Content-Type", "").lower()
                content = res.content
                if "x-bittorrent" in ct or content[:1] == b"d":
                    return ("torrent", content)
                # Maybe response IS a magnet text
                txt = content.decode("utf-8", errors="ignore").strip()
                if txt.startswith("magnet:"):
                    return ("magnet", txt)
            return (None, f"unexpected response {res.status_code} ct={ct}")
    except Exception as e:
        return (None, str(e))
    return (None, "could not resolve")

@app.route("/api/grab/rd", methods=["POST"])
def grab_rd():
    """Add magnet/torrent to Real-Debrid for streaming via Zurg mount"""
    data = request.json or {}
    url = data.get("magnet") or data.get("magnetUrl") or data.get("downloadUrl") or data.get("guid")
    if not url: return jsonify({"error": "no url provided"}), 400
    if not RD_TOKEN: return jsonify({"error": "RD_TOKEN not configured"}), 500

    headers = {"Authorization": f"Bearer {RD_TOKEN}"}
    try:
        kind, payload = _extract_magnet_or_torrent(url)
        if kind == "magnet":
            r = requests.post(f"{RD_API}/torrents/addMagnet", headers=headers,
                            data={"magnet": payload}, timeout=20)
        elif kind == "torrent":
            r = requests.put(f"{RD_API}/torrents/addTorrent", headers=headers,
                            data=payload, timeout=20)
        else:
            return jsonify({"error": f"could not extract magnet: {payload}"}), 500

        if r.status_code not in [200, 201]:
            return jsonify({"error": f"RD: {r.status_code} {r.text[:200]}"}), 500
        tid = r.json().get("id")
        if not tid:
            return jsonify({"error": "RD: no torrent id returned"}), 500
        time.sleep(1)
        sel = requests.post(f"{RD_API}/torrents/selectFiles/{tid}", headers=headers,
                          data={"files": "all"}, timeout=10)
        return jsonify({"ok": True, "id": tid})
    except Exception as e:
        return jsonify({"error": f"{type(e).__name__}: {str(e)[:300]}"}), 500

@app.route("/api/grab/qbit", methods=["POST"])
def grab_qbit():
    """Send magnet/torrent directly to qBittorrent (for private trackers like BJ-Share)"""
    data = request.json or {}
    url = data.get("magnet") or data.get("magnetUrl") or data.get("downloadUrl") or data.get("guid")
    if not url: return jsonify({"error": "no url provided"}), 400

    qbit_user = os.environ.get("QBIT_USER", "admin")
    qbit_pass = os.environ.get("QBIT_PASS", "")

    sess = requests.Session()
    sess.headers.update({"Referer": QBIT_URL})

    try:
        # Login (qBit requires this even with localhost bypass off)
        if qbit_pass:
            login = sess.post(f"{QBIT_URL}/api/v2/auth/login",
                            data={"username": qbit_user, "password": qbit_pass}, timeout=10)
            if login.text.strip() != "Ok.":
                return jsonify({"error": f"qBit login falhou. Configure QBIT_USER/QBIT_PASS no .env, ou habilite \"Bypass auth for IPs in subnet 172.18.0.0/16\" no qBit."}), 500

        # Resolve magnet/torrent
        kind, payload = _extract_magnet_or_torrent(url)
        if kind == "magnet":
            r = sess.post(f"{QBIT_URL}/api/v2/torrents/add",
                         data={"urls": payload, "category": "radarr"}, timeout=20)
        elif kind == "torrent":
            r = sess.post(f"{QBIT_URL}/api/v2/torrents/add",
                         files={"torrents": ("file.torrent", payload)},
                         data={"category": "radarr"}, timeout=20)
        else:
            return jsonify({"error": f"could not resolve magnet: {payload}"}), 500

        if r.status_code == 200:
            return jsonify({"ok": True})
        return jsonify({"error": f"qBit: {r.status_code} {r.text[:200]}"}), 500
    except Exception as e:
        return jsonify({"error": f"{type(e).__name__}: {str(e)[:300]}"}), 500


@app.route("/api/grab/radarr", methods=["POST"])
def grab_radarr():
    data = request.json
    tmdb_id = data.get("tmdb_id")
    if not tmdb_id or not RADARR_KEY: return jsonify({"error": "missing"}), 400
    try:
        h = {"X-Api-Key": RADARR_KEY}
        lookup = requests.get(f"{RADARR_URL}/api/v3/movie/lookup",
                            headers=h, params={"term": f"tmdb:{tmdb_id}"}, timeout=10).json()
        if not lookup: return jsonify({"error": "not found in TMDB lookup"}), 404
        movie = lookup[0]
        profiles = requests.get(f"{RADARR_URL}/api/v3/qualityprofile", headers=h, timeout=5).json()
        folders = requests.get(f"{RADARR_URL}/api/v3/rootfolder", headers=h, timeout=5).json()
        if not profiles or not folders: return jsonify({"error": "no profile/folder"}), 500
        movie["qualityProfileId"] = profiles[0]["id"]
        movie["rootFolderPath"] = folders[0]["path"]
        movie["monitored"] = True
        movie["minimumAvailability"] = "released"
        movie["addOptions"] = {"searchForMovie": True}
        r = requests.post(f"{RADARR_URL}/api/v3/movie", headers=h, json=movie, timeout=15)
        if r.status_code in [200, 201]:
            return jsonify({"ok": True, "id": r.json().get("id")})
        return jsonify({"error": f"{r.status_code} {r.text[:200]}"}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/grab/sonarr", methods=["POST"])
def grab_sonarr():
    data = request.json
    tvdb_id = data.get("tvdb_id")
    tmdb_id = data.get("tmdb_id")
    if not (tvdb_id or tmdb_id) or not SONARR_KEY: return jsonify({"error": "missing"}), 400
    try:
        h = {"X-Api-Key": SONARR_KEY}
        term = f"tvdb:{tvdb_id}" if tvdb_id else f"tmdb:{tmdb_id}"
        lookup = requests.get(f"{SONARR_URL}/api/v3/series/lookup",
                            headers=h, params={"term": term}, timeout=10).json()
        if not lookup: return jsonify({"error": "not found"}), 404
        series = lookup[0]
        profiles = requests.get(f"{SONARR_URL}/api/v3/qualityprofile", headers=h, timeout=5).json()
        folders = requests.get(f"{SONARR_URL}/api/v3/rootfolder", headers=h, timeout=5).json()
        lang_profiles = requests.get(f"{SONARR_URL}/api/v3/languageprofile", headers=h, timeout=5).json()
        series["qualityProfileId"] = profiles[0]["id"]
        series["rootFolderPath"] = folders[0]["path"]
        if lang_profiles: series["languageProfileId"] = lang_profiles[0]["id"]
        series["monitored"] = True
        series["addOptions"] = {"searchForMissingEpisodes": True}
        r = requests.post(f"{SONARR_URL}/api/v3/series", headers=h, json=series, timeout=15)
        if r.status_code in [200, 201]:
            return jsonify({"ok": True})
        return jsonify({"error": f"{r.status_code} {r.text[:200]}"}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/in-library")
def in_library():
    title = request.args.get("title", "").lower()
    year = request.args.get("year", "")
    if not title: return jsonify({"in_hot": False, "in_cold": False, "in_radarr": False, "in_sonarr": False})
    in_hot = False
    if os.path.exists(HOT_DIR):
        for d in os.listdir(HOT_DIR):
            if title in d.lower():
                in_hot = True; break
    in_sonarr = False
    if SONARR_KEY:
        try:
            series = requests.get(f"{SONARR_URL}/api/v3/series", headers={"X-Api-Key": SONARR_KEY}, timeout=5).json()
            for s in series:
                if title in s.get("title","").lower():
                    in_sonarr = True; break
        except: pass
    in_radarr = False
    if RADARR_KEY:
        try:
            movies = requests.get(f"{RADARR_URL}/api/v3/movie", headers={"X-Api-Key": RADARR_KEY}, timeout=5).json()
            for m in movies:
                if title in m.get("title","").lower():
                    in_radarr = True; break
        except: pass
    return jsonify({"in_hot": in_hot, "in_radarr": in_radarr, "in_sonarr": in_sonarr})


# ========== EMBEDDED PLAYER (range-supported file streaming) ==========
import mimetypes
from flask import Response, send_file, abort

LIB_PATHS = {
    "hot": "/media/movies",
    "tv": "/media/tv",
    "cold": "/cold",
    "cold-storage": "/cold-storage",
    "rd": "/realdebrid/torrents",
}

VIDEO_EXTS = (".mkv", ".mp4", ".avi", ".mov", ".webm", ".m4v", ".ts")

def find_video_file(folder):
    """Find largest video file in folder (recursive, depth-limited)"""
    if os.path.isfile(folder):
        return folder if folder.lower().endswith(VIDEO_EXTS) else None
    if not os.path.isdir(folder): return None
    candidates = []
    for root, dirs, files in os.walk(folder):
        for f in files:
            if f.lower().endswith(VIDEO_EXTS):
                p = os.path.join(root, f)
                try:
                    candidates.append((os.path.getsize(p), p))
                except: pass
    if not candidates: return None
    candidates.sort(reverse=True)
    return candidates[0][1]

def find_subtitles(folder, video_path):
    """Find .srt subtitles near the video, prefer pt-br/portuguese ones first"""
    if not os.path.isdir(folder): return []
    subs = []
    video_base = os.path.splitext(os.path.basename(video_path))[0].lower()
    for root, dirs, files in os.walk(folder):
        for f in files:
            if f.lower().endswith((".srt", ".vtt")):
                full = os.path.join(root, f)
                fname = f.lower()
                # Score por relevância
                pt_score = 0
                if any(k in fname for k in ["pt-br", "ptbr", "pt.br", "brazil", "brasil", "portugues", "português", ".pob.", ".por."]):
                    pt_score = 100
                elif any(k in fname for k in [".pt.", "_pt_", "-pt-"]):
                    pt_score = 50
                # Match com nome do vídeo (Movie.2020.PTBR.srt vs Movie.2020.eng.srt)
                if video_base in fname.replace(".srt", "").replace(".vtt", ""):
                    pt_score += 20
                subs.append({
                    "path": full,
                    "name": f,
                    "score": pt_score,
                    "lang": "pt-BR" if pt_score >= 50 else "und"
                })
    subs.sort(key=lambda x: -x["score"])
    return subs

@app.route("/api/play-info/<lib>/<path:name>")
def play_info(lib, name):
    base = LIB_PATHS.get(lib)
    if not base: return jsonify({"error": "lib"}), 404
    target = os.path.join(base, name)
    video = find_video_file(target)
    if not video: return jsonify({"error": "no video found"}), 404
    rel_path = os.path.relpath(video, base)
    folder = target if os.path.isdir(target) else os.path.dirname(target)
    subs = find_subtitles(folder, video)
    sub_list = [{
        "url": f"/subtitles/{lib}/{os.path.relpath(s['path'], base)}",
        "name": s["name"],
        "lang": s["lang"],
        "default": (i == 0 and s["score"] >= 50)
    } for i, s in enumerate(subs[:5])]
    file_size = os.path.getsize(video)
    return jsonify({
        "url": f"/stream/{lib}/{rel_path}",
        "filename": os.path.basename(video),
        "size_gb": round(file_size / (1024**3), 2),
        "extension": os.path.splitext(video)[1].lower().lstrip("."),
        "subtitles": sub_list,
        "jellyfin_fallback": f"https://jellyfin.santadoutrina.cloud"
    })

@app.route("/subtitles/<lib>/<path:filepath>")
def subtitles(lib, filepath):
    """Convert .srt to .vtt on-the-fly for browser compatibility"""
    base = LIB_PATHS.get(lib)
    if not base: abort(404)
    full = os.path.join(base, filepath)
    if not os.path.isfile(full): abort(404)
    if not os.path.realpath(full).startswith(os.path.realpath(base)): abort(403)
    ext = os.path.splitext(full)[1].lower()
    if ext == ".vtt":
        return send_file(full, mimetype="text/vtt")
    if ext == ".srt":
        # Convert SRT to VTT
        try:
            with open(full, "r", encoding="utf-8", errors="ignore") as f:
                srt = f.read()
        except:
            with open(full, "r", encoding="latin-1", errors="ignore") as f:
                srt = f.read()
        # SRT timestamps use comma, VTT uses dot
        vtt = "WEBVTT\n\n" + re.sub(r"(\d{2}:\d{2}:\d{2}),(\d{3})", r"\1.\2", srt)
        return Response(vtt, mimetype="text/vtt")
    abort(404)


@app.route("/stream/<lib>/<path:filepath>")
def stream(lib, filepath):
    base = LIB_PATHS.get(lib)
    if not base: abort(404)
    full = os.path.join(base, filepath)
    if not os.path.isfile(full): abort(404)
    # Security: ensure path is within base
    if not os.path.realpath(full).startswith(os.path.realpath(base)): abort(403)

    range_header = request.headers.get("Range", None)
    file_size = os.path.getsize(full)
    mime = mimetypes.guess_type(full)[0] or "video/mp4"

    if range_header:
        m = re.match(r"bytes=(\d+)-(\d*)", range_header)
        start = int(m.group(1)) if m else 0
        end = int(m.group(2)) if m and m.group(2) else file_size - 1
        end = min(end, file_size - 1)
        length = end - start + 1
        def generate():
            with open(full, "rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = f.read(min(65536, remaining))
                    if not chunk: break
                    remaining -= len(chunk)
                    yield chunk
        rv = Response(generate(), 206, mimetype=mime, direct_passthrough=True)
        rv.headers.set("Content-Range", f"bytes {start}-{end}/{file_size}")
        rv.headers.set("Accept-Ranges", "bytes")
        rv.headers.set("Content-Length", str(length))
        return rv
    return send_file(full, mimetype=mime)


@app.route("/api/discover/tv/<int:tv_id>/seasons")
def tv_seasons(tv_id):
    """Lista temporadas de uma série"""
    try:
        r = requests.get(f"{TMDB_API}/tv/{tv_id}", headers=tmdb_headers(),
                        params={"language": "pt-BR"}, timeout=10)
        d = r.json()
        seasons = [{
            "season_number": s["season_number"],
            "name": s["name"],
            "episode_count": s.get("episode_count", 0),
            "poster_path": s.get("poster_path"),
            "air_date": s.get("air_date"),
            "overview": s.get("overview", "")
        } for s in d.get("seasons", []) if s["season_number"] > 0]
        return jsonify({
            "name": d.get("name"),
            "original_name": d.get("original_name"),
            "seasons": seasons
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/discover/tv/<int:tv_id>/season/<int:season_num>")
def tv_season_episodes(tv_id, season_num):
    """Lista episódios de uma temporada"""
    try:
        r = requests.get(f"{TMDB_API}/tv/{tv_id}/season/{season_num}", headers=tmdb_headers(),
                        params={"language": "pt-BR"}, timeout=10)
        d = r.json()
        episodes = [{
            "episode_number": e["episode_number"],
            "season_number": e["season_number"],
            "name": e.get("name"),
            "overview": e.get("overview", ""),
            "still_path": e.get("still_path"),
            "air_date": e.get("air_date"),
            "vote_average": e.get("vote_average", 0),
            "runtime": e.get("runtime")
        } for e in d.get("episodes", [])]
        return jsonify({"season_number": season_num, "episodes": episodes})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/releases/episode")
def releases_episode():
    """Busca releases de um episódio específico no Prowlarr"""
    title = request.args.get("title", "").strip()
    season = request.args.get("season", "").strip()
    episode = request.args.get("episode", "").strip()
    only_ptbr = request.args.get("ptbr", "0") == "1"
    if not title or not season or not PROWLARR_KEY: return jsonify([])
    
    # Tenta variantes de query: "Show S01E05", "Show 1x05"
    queries = [
        f"{title} S{int(season):02d}E{int(episode):02d}" if episode else f"{title} S{int(season):02d}",
        f"{title} {int(season)}x{int(episode):02d}" if episode else None,
        f"{title} season {int(season)}" if not episode else None,
    ]
    queries = [q for q in queries if q]
    
    all_results = []
    seen = set()
    for q in queries:
        try:
            r = requests.get(f"{PROWLARR_URL}/api/v1/search",
                            headers={"X-Api-Key": PROWLARR_KEY},
                            params={"query": q, "type": "search", "limit": 50}, timeout=20)
            results = r.json() if r.status_code == 200 else []
            for rel in results:
                if rel.get("guid") in seen: continue
                seen.add(rel.get("guid"))
                if NON_VIDEO_PATTERN.search(rel.get("title", "")): continue
                # Tag PT-BR
                titre = rel.get("title", "")
                indexer = rel.get("indexer", "").lower()
                rel["_audio_ptbr"] = bool(PT_BR_KEYWORDS.search(titre)) or any(k in indexer for k in ["bj", "comando", "torrentdosfilmes"])
                rel["_sub_ptbr"] = bool(SUB_PT_KEYWORDS.search(titre)) or rel["_audio_ptbr"]
                all_results.append(rel)
        except: pass
    
    if only_ptbr:
        all_results = [r for r in all_results if r.get("_audio_ptbr") or r.get("_sub_ptbr")]
    all_results.sort(key=lambda x: (x.get("_audio_ptbr", False), x.get("seeders", 0)), reverse=True)
    return jsonify(all_results[:40])


HTML = open("/app/template.html").read() if os.path.exists("/app/template.html") else ""

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
