"""ShepherdPresents data: songs, scripture, services, settings and CCLI usage."""
import csv
import datetime as dt
import json
import os
import re
import sqlite3
import sys
import uuid

SYSTEM_DATA = os.environ.get("SP_SYSTEM_DATA", "/usr/share/shepherdpresents")
if os.name == "nt":
    USER_DATA = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "ShepherdPresents")
elif sys.platform == "darwin":
    USER_DATA = os.path.expanduser("~/Library/Application Support/ShepherdPresents")
else:
    USER_DATA = os.path.join(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share")), "ShepherdPresents")

# Set by the app when someone is signed in to a church: the cloud.Store for that church.
# Songs and services are then kept in the church's account instead of only on this computer.
CLOUD = None
VIDEO_EXT = (".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi")
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


def ensure_dirs():
    for d in ("songs", "services", "media"):
        os.makedirs(os.path.join(USER_DATA, d), exist_ok=True)


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "untitled"


# ---------------------------------------------------------------- settings
DEFAULT_SETTINGS = {
    "church_name": "",
    "ccli_license": "",
    "show_ccli": True,
    "output_screen": -1,          # audience screen; -1 = automatically the second screen
    "confidence_screen": -1,      # stage screen; -1 = automatically the third screen
    "use_confidence": True,
    "font_family": "Inter",
    "font_weight": 600,
    "max_font_px": 84,
    "text_color": "auto",         # auto = white on dark backgrounds, dark on light ones
    "text_shadow": True,
    "lines_per_slide": 4,
    "verses_per_slide": 1,
    "translation": "KJV",
    "default_background": os.path.join(SYSTEM_DATA, "backgrounds", "ShepherdSyncs Teal.jpg"),
    "logo": "",
    "announcement_seconds": 8,
}


class Settings(dict):
    path = os.path.join(USER_DATA, "settings.json")

    def __init__(self):
        super().__init__(DEFAULT_SETTINGS)
        try:
            with open(self.path) as f:
                self.update(json.load(f))
        except (OSError, ValueError):
            pass

    def save(self):
        ensure_dirs()
        with open(self.path, "w") as f:
            json.dump(self, f, indent=1)


# ---------------------------------------------------------------- songs
class Song:
    def __init__(self, data=None, path=None):
        data = data or {}
        self.id = data.get("id") or "song-" + uuid.uuid4().hex[:10]
        self.title = data.get("title", "Untitled song")
        self.author = data.get("author", "")
        self.year = data.get("year", "")
        self.copyright = data.get("copyright", "")
        self.ccli = str(data.get("ccli", "") or "")
        self.sections = [dict(s) for s in data.get("sections", [])]
        self.order = list(data.get("order") or [s["label"] for s in self.sections])
        self.source = data.get("source", "")      # built-in song this church copy came from
        self.base = data.get("base")              # cloud version this copy is based on
        self.path = path
        self.builtin = bool(path and path.startswith(SYSTEM_DATA))

    def to_dict(self):
        return {"id": self.id, "title": self.title, "author": self.author, "year": self.year,
                "copyright": self.copyright, "ccli": self.ccli, "sections": self.sections, "order": self.order,
                "source": self.source, "base": self.base}

    @property
    def cloud(self):
        return bool(CLOUD and self.path and os.path.dirname(os.path.abspath(self.path)) == os.path.abspath(CLOUD.songs_dir))

    def save(self):
        ensure_dirs()
        if CLOUD is not None:
            from .cloud import song_cloud_id
            if not self.cloud:
                if self.builtin and not self.source:
                    self.source = self.id
                self.id = song_cloud_id(os.path.basename(CLOUD.dir), self.id)
                self.path = CLOUD.song_path(self.id)
                self.builtin = False
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.to_dict(), f, indent=1, ensure_ascii=False)
            CLOUD.mark("song", self.id)
            return
        if not self.path or self.builtin:
            self.path = os.path.join(USER_DATA, "songs", slugify(self.title) + "-" + self.id[-6:] + ".json")
            self.builtin = False
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=1, ensure_ascii=False)

    # --- lyrics as editable text: "[Verse 1]\nline\nline\n\n[Chorus]\n..."
    def lyrics_text(self):
        return "\n\n".join(f"[{s['label']}]\n{s['text']}" for s in self.sections)

    def set_lyrics_text(self, text):
        sections, label, lines = [], None, []
        def flush():
            if label is not None or any(l.strip() for l in lines):
                sections.append({"label": label or f"Verse {len(sections) + 1}", "text": "\n".join(lines).strip()})
        for line in text.splitlines():
            m = re.match(r"^\s*\[(.+?)\]\s*$", line)
            if m:
                flush(); label, lines = m.group(1).strip(), []
            else:
                lines.append(line.rstrip())
        flush()
        self.sections = [s for s in sections if s["text"]]
        labels = [s["label"] for s in self.sections]
        self.order = [o for o in self.order if o in labels] or labels
        for l in labels:
            if l not in self.order:
                self.order.append(l)

    def footer(self, settings):
        bits = [self.title]
        who = self.author + (f" ({self.year})" if self.year and self.copyright == "Public Domain" else "")
        if who.strip():
            bits.append(who.strip())
        if self.copyright:
            bits.append(("© " if self.copyright != "Public Domain" and not self.copyright.startswith("©") else "") + self.copyright)
        line = "  |  ".join(bits)
        if settings.get("show_ccli") and self.ccli:
            line += f"\nCCLI Song # {self.ccli}"
            if settings.get("ccli_license"):
                line += f"  |  CCLI License # {settings['ccli_license']}"
        return line

    def slides(self, settings):
        """Each section in order; long sections split into pages of N lines."""
        per = max(1, int(settings.get("lines_per_slide", 4)))
        by_label = {s["label"]: s["text"] for s in self.sections}
        out = []
        for label in self.order:
            text = by_label.get(label)
            if not text:
                continue
            lines = [l for l in text.splitlines() if l.strip()]
            pages = [lines[i:i + per] for i in range(0, len(lines), per)] or [[]]
            for n, page in enumerate(pages):
                tag = label if len(pages) == 1 else f"{label} ({n + 1}/{len(pages)})"
                out.append({"kind": "song", "label": tag, "text": "\n".join(page), "footer": self.footer(settings)})
        return out


SONGSELECT_FOOTER = re.compile(r"^(CCLI Song #|CCLI License #|For use solely|Note:|©|\(c\)|Copyright)", re.I)
SECTION_WORDS = re.compile(r"^(verse|chorus|refrain|bridge|pre-chorus|prechorus|tag|ending|intro|outro|interlude|vamp|coda|misc)(\s*\d+)?\s*$", re.I)


def parse_song_text(text, fallback_title="Imported song"):
    """Import plain text or a CCLI SongSelect .txt lyrics export."""
    raw = [l.rstrip() for l in text.replace("\r", "").split("\n")]
    while raw and not raw[0].strip():
        raw.pop(0)
    song = Song({"title": raw[0].strip() if raw else fallback_title})
    body, ccli, copyright_lines, authors = [], "", [], ""
    for line in raw[1:]:
        s = line.strip()
        m = re.match(r"CCLI Song #\s*(\d+)", s, re.I)
        if m:
            ccli = m.group(1); continue
        if SONGSELECT_FOOTER.match(s):
            if s.startswith(("©", "(c)", "Copyright")):
                copyright_lines.append(re.sub(r"^(©|\(c\)|Copyright)\s*", "", s, flags=re.I))
            continue
        body.append(line)
    # SongSelect puts the authors on the line before "CCLI Song #"; detect a trailing author line
    while body and not body[-1].strip():
        body.pop()
    if body and "|" in body[-1] and not SECTION_WORDS.match(body[-1].strip()):
        authors = body.pop().strip()
    marked = []
    for line in body:
        s = line.strip()
        if SECTION_WORDS.match(s):
            marked.append(f"[{s.title()}]")
        else:
            marked.append(line)
    text2 = "\n".join(marked)
    if "[" not in text2:   # no section headings: blank lines separate verses
        blocks = [b.strip() for b in re.split(r"\n\s*\n", text2) if b.strip()]
        text2 = "\n\n".join(f"[Verse {i + 1}]\n{b}" for i, b in enumerate(blocks))
    song.set_lyrics_text(text2)
    song.ccli = ccli
    song.author = authors.replace(" | ", ", ")
    song.copyright = "; ".join(copyright_lines)
    return song


class SongLibrary:
    def __init__(self):
        self.songs = {}
        self.reload()

    def reload(self):
        self.songs = {}
        user_dir = CLOUD.songs_dir if CLOUD is not None else os.path.join(USER_DATA, "songs")
        for base in (os.path.join(SYSTEM_DATA, "songs"), user_dir):
            if not os.path.isdir(base):
                continue
            for fn in sorted(os.listdir(base)):
                if fn.endswith(".json"):
                    p = os.path.join(base, fn)
                    try:
                        with open(p, encoding="utf-8") as f:
                            s = Song(json.load(f), p)
                        self.songs[s.id] = s   # user copies override built-in ones with the same id
                    except (OSError, ValueError, KeyError):
                        pass
        # a church's own copy of a built-in song replaces it in the list
        copied = {s.source for s in self.songs.values() if s.source and not s.builtin}
        self.hidden = {sid: self.songs[sid] for sid in copied if sid in self.songs and self.songs[sid].builtin}
        for sid in self.hidden:
            del self.songs[sid]

    def get(self, sid):
        """A song by id, following a built-in song to the church's copy of it."""
        if sid in self.songs:
            return self.songs[sid]
        if CLOUD is not None:
            from .cloud import song_cloud_id
            cid = song_cloud_id(os.path.basename(CLOUD.dir), sid)
            if cid in self.songs:
                return self.songs[cid]
        return getattr(self, "hidden", {}).get(sid)

    def sorted(self, query=""):
        q = query.lower().strip()
        items = [s for s in self.songs.values()
                 if not q or q in s.title.lower() or q in s.author.lower() or q in s.ccli
                 or any(q in sec["text"].lower() for sec in s.sections)]
        return sorted(items, key=lambda s: s.title.lower())

    def delete(self, song):
        if song.path and not song.builtin and os.path.exists(song.path):
            os.remove(song.path)
            if song.cloud:
                CLOUD.mark_deleted("song", song.id)
        self.reload()


# ---------------------------------------------------------------- scripture
BOOK_ALIASES = {
    "gen": 1, "ge": 1, "gn": 1, "ex": 2, "exo": 2, "exod": 2, "lev": 3, "lv": 3, "num": 4, "nm": 4, "deut": 5, "dt": 5,
    "josh": 6, "jos": 6, "judg": 7, "jdg": 7, "ru": 8, "1sam": 9, "1sa": 9, "2sam": 10, "2sa": 10, "1kgs": 11, "1ki": 11,
    "2kgs": 12, "2ki": 12, "1chr": 13, "1ch": 13, "2chr": 14, "2ch": 14, "ezr": 15, "neh": 16, "est": 17, "esth": 17,
    "jb": 18, "ps": 19, "psa": 19, "psalm": 19, "pss": 19, "prov": 20, "pr": 20, "prv": 20, "eccl": 21, "ecc": 21,
    "qoh": 21, "song": 22, "sos": 22, "song of songs": 22, "canticles": 22, "isa": 23, "is": 23, "jer": 24, "lam": 25,
    "ezek": 26, "eze": 26, "dan": 27, "dn": 27, "hos": 28, "joe": 29, "jl": 29, "am": 30, "obad": 31, "ob": 31,
    "jon": 32, "mic": 33, "nah": 34, "hab": 35, "zeph": 36, "zep": 36, "hag": 37, "zech": 38, "zec": 38, "mal": 39,
    "matt": 40, "mt": 40, "mk": 41, "mrk": 41, "mar": 41, "lk": 42, "luk": 42, "jn": 43, "jhn": 43, "joh": 43,
    "ac": 44, "act": 44, "rom": 45, "ro": 45, "1cor": 46, "1co": 46, "2cor": 47, "2co": 47, "gal": 48, "eph": 49,
    "phil": 50, "php": 50, "col": 51, "1thess": 52, "1th": 52, "2thess": 53, "2th": 53, "1tim": 54, "1ti": 54,
    "2tim": 55, "2ti": 55, "tit": 56, "phlm": 57, "phm": 57, "philem": 57, "heb": 58, "jas": 59, "jam": 59,
    "1pet": 60, "1pe": 60, "2pet": 61, "2pe": 61, "1jn": 62, "1jo": 62, "2jn": 63, "2jo": 63, "3jn": 64, "3jo": 64,
    "jud": 65, "jde": 65, "rev": 66, "re": 66, "revelations": 66, "rv": 66,
}


class Bible:
    def __init__(self):
        self.db = sqlite3.connect(os.path.join(SYSTEM_DATA, "bible.db"), check_same_thread=False)
        self.books = [r[0] for r in self.db.execute("select name from books order by idx")]
        self.translations = self.db.execute("select code, name from translations order by code").fetchall()
        self.lookup = {}
        for i, n in enumerate(self.books, 1):
            key = n.lower()
            self.lookup[key] = i
            self.lookup[key.replace(" ", "")] = i
            for roman, num in (("1 ", "i "), ("2 ", "ii "), ("3 ", "iii ")):
                if key.startswith(roman):
                    self.lookup[num + key[2:]] = i
                    self.lookup[roman.strip() + key[2:]] = i
        for k, v in BOOK_ALIASES.items():
            self.lookup.setdefault(k, v)

    def find_book(self, name):
        k = re.sub(r"\s+", " ", name.lower().replace(".", "")).strip()
        k = re.sub(r"^(first|1st)\s+", "1 ", re.sub(r"^(second|2nd)\s+", "2 ", re.sub(r"^(third|3rd)\s+", "3 ", k)))
        if k in self.lookup:
            return self.lookup[k]
        if k.replace(" ", "") in self.lookup:
            return self.lookup[k.replace(" ", "")]
        cands = [i for key, i in self.lookup.items() if key.startswith(k) or key.replace(" ", "").startswith(k.replace(" ", ""))]
        return min(cands) if cands and len(set(cands)) == 1 else (min(cands) if cands else None)

    def chapter_count(self, book, tr="KJV"):
        return self.db.execute("select max(chapter) from verses where tr=? and book=?", (tr, book)).fetchone()[0] or 0

    def verse_count(self, book, chapter, tr="KJV"):
        return self.db.execute("select max(verse) from verses where tr=? and book=? and chapter=?", (tr, book, chapter)).fetchone()[0] or 0

    def parse(self, ref):
        """'John 3:16-18', 'Ps 23', 'Rom 8:28, 31', '1 Cor 13:4-8a' -> (book, [(chapter, verse), ...])"""
        ref = ref.strip()
        m = re.match(r"^((?:[1-3]|i{1,3}|first|second|third|1st|2nd|3rd)?\s*[a-zA-Z][a-zA-Z .]*?)\s*(\d+)(?::(.+))?$", ref, re.I)
        if not m:
            raise ValueError("Type a reference like John 3:16, Psalm 23 or Romans 8:28-39.")
        book = self.find_book(m.group(1))
        if not book:
            raise ValueError(f"No book named “{m.group(1).strip()}”. Check the spelling.")
        chapter = int(m.group(2))
        if self.chapter_count(book) == 1 and not m.group(3):   # "Jude 3" means verse 3
            v = chapter
            if not 1 <= v <= self.verse_count(book, 1):
                raise ValueError(f"{self.books[book - 1]} has {self.verse_count(book, 1)} verses.")
            return book, [(1, v)]
        if not 1 <= chapter <= self.chapter_count(book):
            n = self.chapter_count(book)
            raise ValueError(f"{self.books[book - 1]} has {n} chapter{'s' if n != 1 else ''}.")
        verses = []
        if not m.group(3):
            verses = [(chapter, v) for v in range(1, self.verse_count(book, chapter) + 1)]
        else:
            ch = chapter
            for part in re.split(r"\s*[,;]\s*", m.group(3).strip()):
                part = re.sub(r"[a-z]$", "", part)
                rm = re.match(r"^(\d+)(?:\s*[-–]\s*(?:(\d+):)?(\d+))?$", part)
                cm = re.match(r"^(\d+):(\d+)(?:\s*[-–]\s*(\d+))?$", part)
                if cm:   # "…, 4:2-3"
                    ch = int(cm.group(1)); a = int(cm.group(2)); b = int(cm.group(3) or a)
                    verses += [(ch, v) for v in range(a, b + 1)]
                elif rm:
                    a = int(rm.group(1))
                    if rm.group(2):   # cross-chapter range 3:16-4:2
                        end_ch, end_v = int(rm.group(2)), int(rm.group(3))
                        c = ch
                        while c <= end_ch:
                            last = end_v if c == end_ch else self.verse_count(book, c)
                            verses += [(c, v) for v in range(a if c == ch else 1, last + 1)]
                            c += 1
                        ch = end_ch
                    else:
                        b = int(rm.group(3) or a)
                        verses += [(ch, v) for v in range(a, b + 1)]
                else:
                    raise ValueError(f"Couldn't read “{part}”. Use a form like 3:16-18.")
        return book, verses

    def text(self, tr, book, chapter, verse):
        r = self.db.execute("select text from verses where tr=? and book=? and chapter=? and verse=?", (tr, book, chapter, verse)).fetchone()
        return r[0] if r else None

    def passage(self, ref, tr):
        book, verses = self.parse(ref)
        out = [(c, v, self.text(tr, book, c, v)) for c, v in verses]
        out = [x for x in out if x[2]]
        if not out:
            raise ValueError("Those verses aren't in this chapter.")
        return book, out

    @staticmethod
    def format_ref(book_name, verses):
        if not verses:
            return book_name
        (c0, v0), (c1, v1) = verses[0][:2], verses[-1][:2]
        if c0 == c1:
            return f"{book_name} {c0}:{v0}" + (f"-{v1}" if v1 != v0 else "")
        return f"{book_name} {c0}:{v0}-{c1}:{v1}"

    def slides(self, ref, tr, per_slide=1):
        book, verses = self.passage(ref, tr)
        name = self.books[book - 1]
        per = max(1, int(per_slide))
        out = []
        for i in range(0, len(verses), per):
            chunk = verses[i:i + per]
            text = " ".join((f"{v} " if len(chunk) > 1 else "") + t for _, v, t in chunk)
            out.append({"kind": "scripture", "label": self.format_ref(name, chunk),
                        "text": text, "footer": f"{self.format_ref(name, chunk)}  ({tr})"})
        return out, self.format_ref(name, verses)


def media_name(path):
    """A file's name for people: church uploads are stored under an id, so use the name it was uploaded with."""
    base = os.path.basename(path or "")
    if CLOUD is not None and base:
        for m in CLOUD.state.get("media", {}).values():
            if m.get("file") == base:
                return os.path.splitext(m.get("name") or base)[0]
    return os.path.splitext(base)[0]


# ---------------------------------------------------------------- service plan
class ServiceItem:
    """kinds: song, scripture, announcements, media, blank.
    A lower third for the livestream is a "blank" item with data["stream"] = {"type": "lower", line1, line2, image},
    so versions of ShepherdPresents that don't know about lower thirds still open the service.
    Any item can have data["overlay"] = {"ref": picture, "pos": tl|tr|bl|br|center, "size": % of the width};
    a media item with data["fit"] == "contain" shows the picture over the slide background."""
    def __init__(self, kind, **data):
        self.kind = kind
        self.data = data

    @property
    def is_lower_third(self):
        st = self.data.get("stream")
        return self.kind == "blank" and isinstance(st, dict) and st.get("type") == "lower"

    @classmethod
    def lower_third(cls, line1="", line2="", image=""):
        return cls("blank", name="Lower third: " + (line1 or "graphic"),
                   stream={"type": "lower", "line1": line1, "line2": line2, "image": image})

    def to_dict(self):
        return {"kind": self.kind, **self.data}

    @classmethod
    def from_dict(cls, d):
        d = dict(d)
        return cls(d.pop("kind"), **d)

    def title(self, ctx):
        if self.is_lower_third:
            st = self.data["stream"]
            return st.get("line1") or media_name(st.get("image")) or "Lower third"
        if self.kind == "song":
            s = ctx.songs.get(self.data.get("song_id"))
            return s.title if s else "Missing song"
        if self.kind == "scripture":
            return f"{self.data.get('display', self.data.get('ref'))} ({self.data.get('tr')})"
        if self.kind == "announcements":
            return self.data.get("name") or "Announcements"
        if self.kind == "media":
            return media_name(self.data.get("path", "")) or "Media"
        return self.data.get("name") or "Blank"

    def subtitle(self):
        if self.is_lower_third:
            return "Lower third (livestream)"
        if self.kind == "media" and self.data.get("fit") == "contain":
            return "Picture over the background"
        return {"song": "Song", "scripture": "Scripture", "announcements": "Announcements (loops)",
                "media": "Video" if self.data.get("path", "").lower().endswith(VIDEO_EXT) else "Image", "blank": "Background only"}.get(self.kind, self.kind.title())

    def slides(self, ctx):
        bg = self.data.get("background") or None
        if self.kind == "song":
            s = ctx.songs.get(self.data.get("song_id"))
            slides = s.slides(ctx.settings) if s else [{"kind": "blank", "label": "Song not found", "text": "", "footer": ""}]
        elif self.kind == "scripture":
            try:
                slides, _ = ctx.bible.slides(self.data["ref"], self.data.get("tr", "KJV"), self.data.get("per", 1))
            except (ValueError, KeyError) as e:
                slides = [{"kind": "blank", "label": str(e), "text": "", "footer": ""}]
        elif self.kind == "announcements":
            slides = [{"kind": "announcement", "label": a.get("title") or f"Slide {i + 1}", "title": a.get("title", ""),
                       "text": a.get("body", ""), "image": a.get("image", ""), "footer": ""}
                      for i, a in enumerate(self.data.get("slides", []))]
        elif self.kind == "media" and self.data.get("fit") == "contain":
            slides = [{"kind": "picture", "label": self.title(ctx), "image": self.data.get("path", ""), "text": "", "footer": ""}]
        elif self.kind == "media":
            slides = [{"kind": "media", "label": self.title(ctx), "text": "", "footer": ""}]
            bg = self.data.get("path")
        elif self.is_lower_third:
            st = self.data["stream"]
            slides = [{"kind": "lowerthird", "label": "Lower third", "line1": st.get("line1", ""), "line2": st.get("line2", ""),
                       "image": st.get("image", ""), "text": "", "footer": ""}]
        else:
            slides = [{"kind": "blank", "label": self.title(ctx), "text": "", "footer": ""}]
        ov = self.data.get("overlay")
        for s in slides:
            s.setdefault("background", bg)
            if self.kind == "song":
                s["song_id"] = self.data.get("song_id")
            if isinstance(ov, dict) and ov.get("ref"):
                s["overlay"] = ov
        return slides


class Service:
    def __init__(self):
        self.name = "Sunday Service"
        self.date = dt.date.today().isoformat()
        self.items = []
        self.path = None
        self.id = str(uuid.uuid4()) if CLOUD is not None else None
        self.base = None

    def to_dict(self):
        d = {"format": "shepherdpresents-service/1", "name": self.name, "date": self.date,
             "items": [i.to_dict() for i in self.items]}
        if self.id:
            d["id"], d["base"] = self.id, self.base
        return d

    @property
    def cloud(self):
        return bool(CLOUD is not None and self.id)

    def save(self, path=None):
        ensure_dirs()
        if self.cloud and path is None:
            if not self.items and not os.path.exists(CLOUD.service_path(self.id)):
                return CLOUD.service_path(self.id)     # don't create empty services in the church's account
            self.path = CLOUD.service_path(self.id)
            data = json.dumps(self.to_dict(), indent=1, ensure_ascii=False)
            try:
                with open(self.path, encoding="utf-8") as f:
                    if f.read() == data:
                        return self.path               # nothing changed
            except OSError:
                pass
            with open(self.path, "w", encoding="utf-8") as f:
                f.write(data)
            CLOUD.mark("service", self.id)
            return self.path
        self.path = path or self.path or os.path.join(USER_DATA, "services", f"{self.date} {slugify(self.name)}.spservice")
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=1, ensure_ascii=False)
        return self.path

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        s = cls()
        s.name, s.date = d.get("name", s.name), d.get("date", s.date)
        s.items = [ServiceItem.from_dict(x) for x in d.get("items", [])]
        s.path = path
        s.id, s.base = d.get("id"), d.get("base")
        return s


# ---------------------------------------------------------------- CCLI usage log
class UsageLog:
    """Records each song shown, once per song per day, for CCLI reporting."""
    path = os.path.join(USER_DATA, "ccli-usage.csv")

    def __init__(self):
        self.seen = set()

    def record(self, song):
        if not song:
            return
        today = dt.date.today().isoformat()
        key = (today, song.id)
        if key in self.seen:
            return
        self.seen.add(key)
        ensure_dirs()
        new = not os.path.exists(self.path)
        with open(self.path, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["Date", "Song", "CCLI Song #", "Author", "Copyright"])
            w.writerow([today, song.title, song.ccli, song.author, song.copyright])

    def rows(self):
        try:
            with open(self.path, newline="", encoding="utf-8") as f:
                return list(csv.DictReader(f))
        except OSError:
            return []

    def summary(self, since=None):
        """Counts per song (copyrighted songs with a CCLI number), for the reporting period."""
        counts = {}
        for r in self.rows():
            if since and r["Date"] < since:
                continue
            if not r.get("CCLI Song #"):
                continue
            k = (r["Song"], r["CCLI Song #"])
            counts[k] = counts.get(k, 0) + 1
        return sorted(((t, n, c) for (t, n), c in counts.items()), key=lambda x: (-x[2], x[0]))


def list_media(folder):
    out = []
    if os.path.isdir(folder):
        for fn in sorted(os.listdir(folder)):
            if fn.lower().endswith(IMAGE_EXT + VIDEO_EXT):
                out.append(os.path.join(folder, fn))
    return out


class Context:
    def __init__(self):
        ensure_dirs()
        self.cloud = CLOUD
        self.settings = Settings()
        self.songs = SongLibrary()
        self.bible = Bible()
        self.usage = UsageLog()
