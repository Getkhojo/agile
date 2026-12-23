"""Checks for files and form posts that come from the public careers page.

  check_cv(path, ext)       -> None or an error message. PDF and DOCX only; no scripts, macros, embedded files,
                               launch actions or external templates; no password-protected or broken files.
  clean_video(path)         -> (new_path, seconds) or raises ValueError. ffprobe must find a real video stream;
                               ffmpeg copies only the first video and audio stream into a fresh file (drops metadata,
                               attachments, subtitles and anything else hidden in the container).
  Captcha                   -> Cloudflare Turnstile when TURNSTILE_SITE_KEY / TURNSTILE_SECRET are set, otherwise a
                               built-in check: a signed challenge given when the form opens, a small proof-of-work the
                               browser solves when the candidate ticks "I am not a robot", and a minimum time on the form.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

# ------------------------------------------------------------------ CV
PDF_BAD = {"/JS", "/JavaScript", "/Launch", "/EmbeddedFile", "/EmbeddedFiles", "/RichMedia", "/XFA",
           "/SubmitForm", "/ImportData", "/Sound", "/Movie"}
DOCX_BAD_PARTS = re.compile(r"(vbaProject\.bin|vbaData\.xml|/activeX/|/embeddings/|\.bin$)", re.I)
DOCX_MAX_UNPACKED = 60 * 1024 * 1024
DOCX_MAX_FILES = 1500


def _pdf_name_decode(raw: bytes) -> bytes:
    # PDF names may hide letters as #xx (e.g. /J#61vaScript)
    return re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m.group(1), 16)]), raw)


def check_pdf(path):
    data = Path(path).read_bytes()
    if not data.startswith(b"%PDF"):
        return "This is not a real PDF file."
    names = {n.decode("latin-1") for n in re.findall(rb"/[A-Za-z0-9#]+", _pdf_name_decode(data))}
    bad = names & PDF_BAD
    if bad:
        return "This PDF has scripts or attachments inside. Please save your CV again as a plain PDF and upload it."
    try:
        from pypdf import PdfReader
        from pypdf.generic import DictionaryObject, ArrayObject, IndirectObject
    except Exception:
        return None  # raw scan above already ran
    try:
        rd = PdfReader(str(path), strict=False)
        if rd.is_encrypted:
            return "This PDF is password protected. Please upload it without a password."
        if not len(rd.pages):
            return "This PDF has no pages."
        seen, stack = set(), [rd.trailer]
        steps = 0
        while stack and steps < 200000:
            steps += 1
            o = stack.pop()
            if isinstance(o, IndirectObject):
                key = (o.idnum, o.generation)
                if key in seen:
                    continue
                seen.add(key)
                o = o.get_object()
            if isinstance(o, DictionaryObject):
                for k, v in o.items():
                    if k in PDF_BAD or (k == "/S" and str(v) in PDF_BAD):
                        return ("This PDF has scripts or attachments inside. "
                                "Please save your CV again as a plain PDF and upload it.")
                    stack.append(v)
            elif isinstance(o, ArrayObject):
                stack.extend(o)
    except Exception:
        return "This PDF could not be read. Please save it again and upload it."
    return None


def check_docx(path):
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        return "This Word file could not be read. Please save it again as .docx or PDF."
    with z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        if len(infos) > DOCX_MAX_FILES or sum(i.file_size for i in infos) > DOCX_MAX_UNPACKED:
            return "This Word file is not a normal CV. Please upload a PDF."
        if "word/document.xml" not in names or "[Content_Types].xml" not in names:
            return "This is not a Word .docx file. Please upload a PDF or .docx."
        if any(DOCX_BAD_PARTS.search(n) for n in names):
            return "This Word file has macros or embedded objects. Please save it as a PDF and upload that."
        if any(".." in n or n.startswith("/") for n in names):
            return "This Word file is damaged. Please upload a PDF."
        ct = z.read("[Content_Types].xml").decode("utf-8", "ignore")
        if "macroEnabled" in ct or "vbaProject" in ct:
            return "Macro-enabled Word files are not accepted. Please upload a PDF or a normal .docx."
        for n in names:
            if n.endswith(".rels"):
                rels = z.read(n).decode("utf-8", "ignore")
                for m in re.finditer(r"<Relationship\b[^>]*>", rels):
                    tag = m.group(0)
                    if 'TargetMode="External"' in tag and not re.search(r'Type="[^"]*/hyperlink"', tag):
                        return "This Word file links to outside content. Please save it as a PDF and upload that."
    return None


def check_cv(path, ext):
    if ext == ".pdf":
        return check_pdf(path)
    if ext == ".docx":
        return check_docx(path)
    return "CV must be a PDF or a Word .docx file."


# ------------------------------------------------------------------ video
VIDEO_MAX_SECONDS = int(os.environ.get("HIRING_VIDEO_MAX_SECONDS", "90"))


def have_ffmpeg():
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                         capture_output=True, timeout=60)
    if out.returncode != 0:
        raise ValueError("This video could not be read. Please record it again.")
    return json.loads(out.stdout or b"{}")


def clean_video(path):
    """Re-pack the video into a clean file. Returns (new_path, seconds). Raises ValueError with a message."""
    path = Path(path)
    if not have_ffmpeg():
        return path, None
    info = probe(path)
    streams = info.get("streams") or []
    video = [s for s in streams if s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic") != 1]
    if not video:
        raise ValueError("No video found in this file. Please record or upload your video again.")
    fmt = (info.get("format") or {}).get("format_name", "")
    if not any(x in fmt for x in ("matroska", "webm", "mp4", "mov")):
        raise ValueError("Video must be MP4, MOV or WebM.")
    ext = ".webm" if ("webm" in fmt or "matroska" in fmt) else ".mp4"
    out = path.with_name("video.clean" + ext)
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(path), "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
           "-map_metadata", "-1", "-map_chapters", "-1", "-dn", "-sn"]
    if ext == ".mp4":
        cmd += ["-movflags", "+faststart"]
    r = subprocess.run(cmd + [str(out)], capture_output=True, timeout=180)
    if r.returncode != 0 or not out.exists() or out.stat().st_size == 0:
        out.unlink(missing_ok=True)
        raise ValueError("This video could not be processed. Please record it again.")
    try:
        secs = float((probe(out).get("format") or {}).get("duration") or 0)
    except Exception:
        secs = 0.0
    if secs > VIDEO_MAX_SECONDS:
        out.unlink(missing_ok=True)
        raise ValueError("Your video is %d seconds long. Please keep it to about 1 minute." % round(secs))
    if secs and secs < 5:
        out.unlink(missing_ok=True)
        raise ValueError("Your video is too short. Please record about 1 minute.")
    return out, (round(secs, 1) if secs else None)


# ------------------------------------------------------------------ captcha
TS_SITE = os.environ.get("TURNSTILE_SITE_KEY", "").strip()
TS_SECRET = os.environ.get("TURNSTILE_SECRET", "").strip()
POW_BITS = int(os.environ.get("HIRING_POW_BITS", "17"))
MIN_FORM_SECONDS = int(os.environ.get("HIRING_MIN_FORM_SECONDS", "8"))
CHALLENGE_TTL = 6 * 3600
_KEY = (os.environ.get("ATE_SECRET") or os.environ.get("ATE_ADMIN_TOKEN") or "").encode() or secrets.token_bytes(32)
_used = {}


def config():
    return {"provider": "turnstile", "site_key": TS_SITE} if TS_SITE and TS_SECRET else {"provider": "builtin", "bits": POW_BITS}


def _sign(text):
    return hmac.new(_KEY, text.encode(), hashlib.sha256).hexdigest()[:32]


def new_challenge():
    cid = secrets.token_hex(8)
    ts = int(time.time())
    salt = secrets.token_hex(8)
    body = "%s.%d.%s.%d" % (cid, ts, salt, POW_BITS)
    return {"challenge": body + "." + _sign(body), "salt": salt, "bits": POW_BITS}


def _leading_zero_bits(digest):
    n = 0
    for b in digest:
        if b == 0:
            n += 8
            continue
        n += 8 - b.bit_length()
        break
    return n


def verify(token, ip=""):
    """None when the candidate passed, else a message."""
    token = (token or "").strip()
    if not token:
        return "Please tick \"I am not a robot\"."
    if TS_SITE and TS_SECRET:
        try:
            data = urllib.parse.urlencode({"secret": TS_SECRET, "response": token[:2048], "remoteip": ip}).encode()
            with urllib.request.urlopen("https://challenges.cloudflare.com/turnstile/v0/siteverify", data, timeout=10) as r:
                res = json.loads(r.read())
            return None if res.get("success") else "The robot check failed. Please tick it again."
        except Exception:
            return "The robot check could not be confirmed. Please try again in a minute."
    try:
        cid, ts, salt, bits, sig, nonce = token.split(".")
        ts, bits = int(ts), int(bits)
    except ValueError:
        return "The robot check failed. Please tick it again."
    body = "%s.%d.%s.%d" % (cid, ts, salt, bits)
    now = time.time()
    if not hmac.compare_digest(sig, _sign(body)) or bits < POW_BITS or now - ts > CHALLENGE_TTL:
        return "The robot check expired. Please tick it again."
    if now - ts < MIN_FORM_SECONDS:
        return "Please wait a few seconds, then tick the robot check again and submit."
    if len(nonce) > 20 or _leading_zero_bits(hashlib.sha256((salt + nonce).encode()).digest()) < bits:
        return "The robot check failed. Please tick it again."
    for k in [k for k, t in _used.items() if now - t > CHALLENGE_TTL]:
        _used.pop(k, None)
    if cid in _used:
        return "The robot check was already used. Please tick it again."
    _used[cid] = now
    return None


# ------------------------------------------------------------------ timed English test
TEST_SECONDS = int(os.environ.get("HIRING_TEST_SECONDS", "300"))
TEST_GRACE = 20            # network delay


def test_start(job):
    ts = int(time.time())
    body = "%s.%d.%s" % (job, ts, secrets.token_hex(6))
    return {"token": body + "." + _sign("test:" + body), "started": ts, "now": ts, "limit": TEST_SECONDS}


def test_started(token, job):
    """Start time of a valid test token for this job, else None."""
    try:
        j, ts, nonce, sig = (token or "").split(".")
        ts = int(ts)
    except ValueError:
        return None
    if j != job or not hmac.compare_digest(sig, _sign("test:%s.%d.%s" % (j, ts, nonce))):
        return None
    return ts


def test_result(job, grammar, seconds):
    import base64
    body = base64.urlsafe_b64encode(json.dumps({"j": job, "g": grammar, "s": seconds, "t": int(time.time())},
                                               separators=(",", ":")).encode()).decode().rstrip("=")
    return body + "." + _sign("res:" + body)


def read_result(token, job):
    """(grammar, seconds) from a signed test result for this job (valid 3 days), else None."""
    import base64
    try:
        body, sig = (token or "").rsplit(".", 1)
        if not hmac.compare_digest(sig, _sign("res:" + body)):
            return None
        d = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except Exception:
        return None
    if d.get("j") != job or time.time() - d.get("t", 0) > 3 * 86400:
        return None
    return d.get("g") or {}, d.get("s")
