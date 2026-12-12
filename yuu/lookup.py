"""查词：离线 ECDICT 优先，在线接口兜底，带缓存。

三件事：
  1. 把 OCR 出来的碎词还原成能查的单词（去标点、还原词形）
  2. 按 provider 链依次查
  3. 结果缓存，重复悬停不再请求网络
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

CJK = re.compile(r"[\u4e00-\u9fff]")
CLEAN = re.compile(r"^[^A-Za-z']+|[^A-Za-z']+$")

# 常见词形还原（够用就好，真正的词形表在 ECDICT 的 exchange 字段里）
_SUFFIX_RULES = [
    ("ies", "y"), ("ves", "f"), ("ses", "s"), ("ches", "ch"), ("shes", "sh"),
    ("xes", "x"), ("ing", ""), ("ing", "e"), ("ed", ""), ("ed", "e"),
    ("es", ""), ("s", ""), ("er", ""), ("est", ""), ("ly", ""),
]


@dataclass
class Entry:
    word: str = ""
    phonetic: str = ""
    lines: list[str] = field(default_factory=list)   # 中文释义 / 译文
    source: str = ""                                  # ecdict / google_free / ...
    note: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.lines)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Entry":
        return cls(
            word=d.get("word", ""),
            phonetic=d.get("phonetic", ""),
            lines=list(d.get("lines") or []),
            source=d.get("source", ""),
            note=d.get("note", ""),
        )


def normalize(raw: str) -> str:
    """'Don't,' -> \"don't\"；保留内部撇号和连字符。"""
    w = (raw or "").strip()
    w = w.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", "").replace("\u201d", "")
    w = w.replace("—", "-").replace("–", "-")
    w = CLEAN.sub("", w)
    return w.strip("'-")


def prefix_bounds(prefix: str) -> tuple[str, str]:
    """'under' -> ('under', 'undeS')，用索引范围查代替慢死的 LIKE。"""
    if not prefix:
        return "", "\uffff"
    return prefix, prefix[:-1] + chr(ord(prefix[-1]) + 1)


# 常见缩写：字幕里出现频率极高，词典里却查不到，手工补一下
CONTRACTIONS: dict[str, tuple[str, str]] = {
    "don't": ("do not", "do"), "doesn't": ("does not", "do"),
    "didn't": ("did not", "do"), "can't": ("cannot", "can"),
    "couldn't": ("could not", "could"), "won't": ("will not", "will"),
    "wouldn't": ("would not", "would"), "shouldn't": ("should not", "should"),
    "isn't": ("is not", "be"), "aren't": ("are not", "be"),
    "wasn't": ("was not", "be"), "weren't": ("were not", "be"),
    "haven't": ("have not", "have"), "hasn't": ("has not", "have"),
    "hadn't": ("had not", "have"), "i'm": ("I am", "i"),
    "i've": ("I have", "i"), "i'll": ("I will", "i"), "i'd": ("I would", "i"),
    "you're": ("you are", "you"), "you've": ("you have", "you"),
    "you'll": ("you will", "you"), "you'd": ("you would", "you"),
    "we're": ("we are", "we"), "we've": ("we have", "we"),
    "we'll": ("we will", "we"), "they're": ("they are", "they"),
    "they've": ("they have", "they"), "they'll": ("they will", "they"),
    "it's": ("it is", "it"), "that's": ("that is", "that"),
    "there's": ("there is", "there"), "let's": ("let us", "let"),
    "he's": ("he is", "he"), "she's": ("she is", "she"),
    "who's": ("who is", "who"), "what's": ("what is", "what"),
    "here's": ("here is", "here"), "ain't": ("am not", "be"),
    "gonna": ("going to", "go"), "wanna": ("want to", "want"),
    "gotta": ("got to", "get"), "kinda": ("kind of", "kind"),
    "dunno": ("don't know", "know"), "y'all": ("you all", "you"),
}


def variants(word: str) -> list[str]:
    """生成可能是原形的候选，按可信度排序。"""
    w = word.lower()
    out = [w]
    if len(w) <= 3:
        return out
    for suf, rep in _SUFFIX_RULES:
        if w.endswith(suf) and len(w) - len(suf) >= 2:
            base = w[: -len(suf)] + rep
            if base not in out:
                out.append(base)
            if suf in ("ed", "ing") and len(w) - len(suf) >= 3:
                # stopped -> stop, running -> run
                if len(base) >= 2 and base[-1] == base[-2]:
                    dbl = base[:-1]
                    if dbl not in out:
                        out.append(dbl)
    return out


def _letters(text: str) -> str:
    return "".join(ch for ch in (text or "").lower() if ch.isalpha())


class Ecdict:
    """ECDICT（skywind3000）SQLite 版，含 ~77 万词条。"""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        if not self.path.is_absolute():
            self.path = (Path(__file__).resolve().parent.parent / self.path)
        self._conn: sqlite3.Connection | None = None
        self._lock = threading.Lock()

    @property
    def exists(self) -> bool:
        return self.path.is_file()

    def _db(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
            self._conn.row_factory = sqlite3.Row
        return self._conn

    def query(self, word: str) -> Entry | None:
        if not self.exists:
            return None
        # 同一个 sw 可能对应多条（'cap' 和 '.cap' 都归到 cap），
        # 优先取词形完全一致、且词频最高的那条
        order = (
            "ORDER BY (word = ? COLLATE NOCASE) DESC,"
            " (CASE WHEN frq > 0 THEN frq ELSE 999999 END) ASC, length(word) ASC LIMIT 1"
        )
        try:
            with self._lock:
                db = self._db()
                for cand in variants(word):
                    row = db.execute(
                        "SELECT word, phonetic, translation, definition "
                        "FROM stardict WHERE sw = ? " + order,
                        (cand, cand),
                    ).fetchone()
                    if row:
                        return self._row_to_entry(row, word)
                    lo, hi = prefix_bounds(cand)
                    row = db.execute(
                        "SELECT word, phonetic, translation, definition "
                        "FROM stardict WHERE sw >= ? AND sw < ? " + order,
                        (lo, hi, cand),
                    ).fetchone()
                    if row:
                        # 前缀命中只在词本身查不到时兜底，且要求足够接近
                        if len(row["word"]) - len(cand) <= 2:
                            return self._row_to_entry(row, word)
        except sqlite3.Error:
            return None
        return None

    def suggest(self, prefix: str, limit: int = 6) -> list[str]:
        if not self.exists:
            return []
        try:
            lo, hi = prefix_bounds(prefix.lower())
            with self._lock:
                rows = self._db().execute(
                    "SELECT word FROM stardict WHERE sw >= ? AND sw < ? AND frq > 0 "
                    "ORDER BY frq DESC LIMIT ?",
                    (lo, hi, limit),
                ).fetchall()
            return [r["word"] for r in rows]
        except sqlite3.Error:
            return []

    @staticmethod
    def _row_to_entry(row: sqlite3.Row, query: str = "") -> Entry:
        def clean(field: str) -> str:
            return (row[field] or "").replace("\\n", "\n").strip()

        lines: list[str] = []
        for line in clean("translation").splitlines():
            line = line.strip()
            if not line or line.startswith("[网络]"):  # 机翻噪音
                continue
            if line not in lines:
                lines.append(line)
        if not lines:
            for line in clean("definition").splitlines():
                line = line.strip()
                if line:
                    lines.append(line)
                    if len(lines) >= 2:
                        break

        headword = (row["word"] or "").strip()
        entry = Entry(
            # 显示用户悬停的那个词更直觉，词典 headword 只在明显不同时提示
            word=query or headword,
            phonetic=(row["phonetic"] or "").strip(),
            lines=lines[:6],
            source="ecdict",
        )
        if headword and _letters(headword) != _letters(query) and not _letters(query).startswith(_letters(headword)):
            entry.note = f"词典: {headword}"
        return entry


def _get_json(url: str, timeout: float) -> dict | None:
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


class Translator:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.chain: list[str] = list(cfg.get("chain") or ["ecdict"])
        self.timeout = float(cfg.get("timeout", 4))
        self.ecdict = Ecdict(cfg.get("ecdict_path", "data/ecdict.db"))
        api = cfg.get("api") or {}
        self.api_base = (api.get("base_url") or "").rstrip("/")
        self.api_key = api.get("api_key") or ""
        self.api_model = api.get("model") or ""

        self._cache: dict[str, Entry] = {}
        self._lock = threading.Lock()
        self._cache_path = Path(__file__).resolve().parent.parent / "data" / "cache.json"
        self._dirty = False
        self._load_cache()

    # ---------------------------------------------------------- 缓存
    def _load_cache(self) -> None:
        try:
            raw = json.loads(self._cache_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._cache = {
                    k: Entry.from_dict(v) for k, v in raw.items() if isinstance(v, dict)
                }
        except (OSError, json.JSONDecodeError):
            pass

    def save_cache(self) -> None:
        if not self._dirty:
            return
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            if len(self._cache) > 4000:  # 简单封顶
                for k in list(self._cache)[: len(self._cache) - 4000]:
                    self._cache.pop(k, None)
            self._cache_path.write_text(
                json.dumps(
                    {k: v.to_dict() for k, v in self._cache.items()}, ensure_ascii=False
                ),
                encoding="utf-8",
            )
            self._dirty = False
        except OSError:
            pass

    # ---------------------------------------------------------- 主入口
    def lookup(self, raw_word: str) -> Entry:
        word = normalize(raw_word)
        if not word:
            return Entry(word=raw_word, note="没识别出有效单词")

        key = word.lower()
        with self._lock:
            hit = self._cache.get(key)
        if hit is not None:
            return hit

        entry = self._lookup_uncached(word)
        if entry.ok:
            with self._lock:
                self._cache[key] = entry
                self._dirty = True
        return entry

    def _lookup_uncached(self, word: str) -> Entry:
        is_phrase = " " in word
        errors: list[str] = []

        low = word.lower()
        if low in CONTRACTIONS:
            return self._contraction(word, *CONTRACTIONS[low])

        for provider in self.chain:
            try:
                if provider == "ecdict":
                    if is_phrase:  # 短语词典里基本没有，直接跳过
                        continue
                    if not self.ecdict.exists:
                        errors.append("ECDICT 未安装")
                        continue
                    entry = self.ecdict.query(word)
                    if entry and entry.ok:
                        return entry
                elif provider == "google_free":
                    entry = self._google_free(word)
                    if entry and entry.ok:
                        return entry
                elif provider == "mymemory":
                    entry = self._mymemory(word)
                    if entry and entry.ok:
                        return entry
                elif provider == "openai":
                    entry = self._openai(word)
                    if entry and entry.ok:
                        return entry
            except Exception as exc:  # 网络/接口异常都不该让程序崩
                errors.append(f"{provider}: {type(exc).__name__}")

        # 全部失败：给点提示，短语再拆词兜底
        if is_phrase:
            parts = [p for p in re.split(r"\s+", word) if p]
            glosses = []
            for p in parts[:5]:
                e = self.ecdict.query(p)
                if e and e.ok:
                    glosses.append(f"{p}: {e.lines[0]}")
            if glosses:
                return Entry(word=word, lines=glosses, source="ecdict", note="逐词解释")
        hint = "；".join(errors) if errors else ""
        if not self.ecdict.exists and "ecdict" in self.chain:
            hint = hint or "未安装离线词典"
        return Entry(word=word, note=hint or "没查到")

    def _contraction(self, word: str, expansion: str, base: str) -> Entry:
        lines = [f"{word} = {expansion}"]
        entry = self.ecdict.query(base) if self.ecdict.exists else None
        if entry and entry.ok:
            lines.extend(entry.lines[:3])
        return Entry(word=word, lines=lines, source="ecdict" if entry else "", note="缩写形式")

    # ---------------------------------------------------------- 在线 provider
    def _google_free(self, word: str) -> Entry | None:
        q = urllib.parse.quote(word)
        url = (
            "https://translate.googleapis.com/translate_a/single"
            f"?client=gtx&sl=en&tl=zh-CN&dt=t&q={q}"
        )
        data = _get_json(url, self.timeout)
        if not data or not data[0]:
            return None
        text = "".join(seg[0] for seg in data[0] if seg and seg[0]).strip()
        if not text or not CJK.search(text):
            return None
        return Entry(word=word, lines=[text], source="google")

    def _mymemory(self, word: str) -> Entry | None:
        q = urllib.parse.quote(word)
        url = f"https://api.mymemory.translated.net/get?q={q}&langpair=en|zh-CN"
        data = _get_json(url, self.timeout)
        text = (((data or {}).get("responseData") or {}).get("translatedText") or "").strip()
        if not text or not CJK.search(text):
            return None
        return Entry(word=word, lines=[text], source="mymemory")

    def _openai(self, word: str) -> Entry | None:
        if not (self.api_base and self.api_key and self.api_model):
            return None
        payload = {
            "model": self.api_model,
            "temperature": 0.2,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "你是英汉词典。用户给一个英文单词或短语，只输出中文释义："
                        "每行一条，以词性开头（如 n. / v. / adj.），最多 3 行，"
                        "不要英文解释、不要例句、不要客套。"
                    ),
                },
                {"role": "user", "content": word},
            ],
        }
        req = urllib.request.Request(
            f"{self.api_base}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        text = data["choices"][0]["message"]["content"].strip()
        lines = [l.strip("-• ").strip() for l in text.splitlines() if l.strip()]
        if not lines:
            return None
        return Entry(word=word, lines=lines[:5], source="api")
