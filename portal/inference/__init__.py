"""CPU-only, one-turn, project-scoped Chinese generation without a model server.

One process per call. A model or binary not matching the official checksums is
never executed. No prompt files, command-line user data, remote fallback, shared
context, session caches or listening ports. The application authenticates and
rechecks project access before displaying any generated text.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import threading
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BIN = ROOT / "bin"
EXE = BIN / "llama-completion.exe"
MODEL = ROOT / "qwen2.5-1.5b-instruct-q4_k_m.gguf"
MANIFEST = ROOT / "runtime-sha256.json"
HD = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"
HM = "d7365b493f8c85e1d24aad89b24ca43cd103113d88ab1b76799782b45b7fa827"
HS = "089db8b04430e807441c2108d8a99f197501a68670d8b56f48d3f6de62a01e8f"
MISSING = "现有资料不足以支持回答，请核对下方原文或补充材料。"
_mutex = threading.Lock()
_running = threading.Lock()
_checked = {}


def _verify(path, digest):
    if path.is_symlink() or not path.is_file():
        return False
    st = path.stat()
    stamp = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, digest)
    if _checked.get(path) != stamp:
        with path.open("rb") as data:
            if hashlib.file_digest(data, "sha256").hexdigest() != digest:
                return False
        _checked[path] = stamp
    return True


def available() -> bool:
    """First call verifies all bytes; subsequent calls recheck changed files."""
    if os.name != "nt":
        return False
    with _mutex:
        try:
            if BIN.is_symlink() or not _verify(MANIFEST, HM) or not _verify(ROOT / "system.txt", HS):
                return False
            checks = json.loads(MANIFEST.read_text("utf-8"))
            if sorted(checks) != sorted(p.name for p in BIN.iterdir()):
                return False
            if not all(_verify(BIN / part, check) for part, check in checks.items()):
                return False
            return _verify(MODEL, HD)
        except (OSError, ValueError):
            return False


def _clean(value, limit):
    # In llama-completion interactive mode, line endings and special token
    # delimiters control conversations. Never forward them from documents.
    if not isinstance(value, str):
        return ""
    text = unicodedata.normalize("NFKC", value[:4096])
    text = re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]", " ", text)
    text = text.translate(str.maketrans("<>[]", "〈〉〔〕"))
    return " ".join(text.split())[:limit]


def _norm(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).lower() if c.isalnum())


def _pairs(text):
    a = _norm(text)
    return {a[i:i+2] for i in range(len(a)-1)}


def _window(text, focus, size):
    if len(text) <= size:
        return text
    # Select one contiguous extract, keeping the strongest matching phrase.
    starts = range(0, len(text)-size+9, 9)
    start = max(starts, key=lambda i: len(_pairs(text[i:i+size]) & focus))
    start = min(start, len(text)-size)
    return text[start:start+size]


def _prompt(question, snippets, history):
    q = _clean(question, 120)
    if not q or not isinstance(snippets, list):
        return "", {}
    context = []
    for h in (history or [])[-4:]:
        if not isinstance(h, dict) or h.get("role") not in ("user", "assistant"):
            continue
        msg = _clean(h.get("content"), 44)
        if msg:
            context.append(("问" if h["role"] == "user" else "答") + "：" + msg)
    # Keep preceding turns to resolve a follow-up; past answers are never evidence.
    lead = "上文：" + "；".join(context)[-60:] + "。" if context else ""
    raw = {i: _clean(s, 600) for i, s in enumerate(snippets[:6], 1)}
    raw = {i:s for i,s in raw.items() if s and _on_topic(q, s)}
    if not raw:
        return "", {}
    focus = _pairs(q)
    rank = lambda key: (len(focus & _pairs(raw[key])), -key)
    keys = sorted(raw, key=rank, reverse=True)[:2]
    size = max(44, (112 - min(len(lead), 24)) // len(keys))
    evidence = {i:_window(raw[i], focus, size) for i in sorted(keys)}
    source = " ".join(f"[{i}] {s}" for i,s in evidence.items())
    return lead + "资料：" + source + " 问题：" + q + "。", evidence


# Specific questions require evidence about the requested attribute, even when
# another attribute (same person, same specimen) matches perfectly.
_FIELDS = (
    (r"毕业|学校|大学|院校|母校|就读", r"毕业|学校|大学|院校|学院|就读|学位|母校"),
    (r"学历|学位|博士|硕士|本科", r"学历|学位|博士|硕士|本科|研究生|专科"),
    (r"获奖|奖项|荣誉", r"奖|荣誉"),
    (r"电话|手机号|联系方式", r"电话|手机|联系|1[3-9][0-9]{9}"),
    (r"专利", r"专利|CN[0-9]{5,}"),
    (r"营收|营业收入|利润", r"营收|收入|利润"),
    (r"哪年|哪一年|年份", r"(?:19|20)\d\d|年"),
    (r"厚度|多厚", r"厚|微米|毫米|μm|mm|nm"),
    (r"压力|压差", r"压|[kM]?Pa|bar"),
    (r"设备|仪器", r"设备|仪器|生产线|装置|试验台|机|仪|系统"),
)


def _on_topic(q, snippet):
    return all(not re.search(query, q, re.I) or re.search(evidence, snippet, re.I)
               for query, evidence in _FIELDS)


def _numbers(text):
    return set(re.findall(r"(?<!\d)[+-]?\d+(?:\.\d+)?%?", text.replace("−", "-")))


def _supports(claim, text):
    """Pair a claim to a retrieved passage. Never certify its truth."""
    stmt = _norm(claim)
    if not stmt or not _numbers(claim) <= _numbers(text):
        return 0
    if stmt in _norm(text):
        return 1
    if bool(re.search("没有|不|未|无", claim)) != bool(re.search("没有|不|未|无", text)):
        return 0
    words = _pairs(claim)
    if len(words) < 2:
        return 0
    overlap = len(words & _pairs(text)) / len(words)
    return overlap if overlap >= 0.6 else 0


def _ground(output, evidence, question=""):
    # Internal strings, shell prompts, partial generations and untrusted markup
    # should never appear in user-visible output.
    output = output.strip().removeprefix(">").strip()
    output = output.split("[end of text]")[0].strip()
    if (not output or re.search(r"<|>|资料不足|无法确定|无法回答|没有提供|没有提及|未提[及供]|未提供", output)
            or not re.search(r"[\u4e00-\u9fff0-9]", output)):
        return MISSING
    answer = []
    for part in re.split(r"[\n。！？；]+", output):
        statement = re.sub(r"[\[【]\s*\d{1,4}(?:\s*[,、，]\s*\d+)*\s*[\]】]", "", part)
        statement = re.sub(r"^\s*(?:(?:回答|答案|答复|依据|答)[:：]|[-*]|\d+[.、]\s*)", "", statement)
        statement = statement.strip(" \t\r，,。*")
        if not statement:
            continue
        canonical = unicodedata.normalize("NFKC", statement)
        score, _, num = max((_supports(canonical, snippet),
                            len(_pairs(question) & _pairs(snippet)), -index)
                           for index, snippet in evidence.items())
        if not score:
            continue
        line = f"{statement}。[{-num}]"
        if len(line) > 92:
            continue
        if line not in answer:
            answer.append(line)
        if sum(map(len, answer)) >= 70 or len(answer) >= 3:
            break
    return "\n".join(answer) if answer else MISSING


def _run(prompt):
    threads = str(min(8, os.cpu_count() or 2))
    # The executable expects narrow paths for argv on Windows. cwd handles
    # Unicode paths; only ASCII basenames enter the C runtime.
    cmd = [str(EXE), "-m", MODEL.name, "-t", threads, "-tb", threads,
           "-c", "2048", "-n", "320", "--temp", "0", "--fit", "off",
           "--no-repack", "--no-escape", "--reasoning", "off", "--no-display-prompt",
           "--simple-io", "--no-warmup", "--offline", "--color", "off",
           "--conversation", "--single-turn", "-sysf", "system.txt"]
    env = {k:os.environ[k] for k in ("SystemRoot","WINDIR","SystemDrive","NUMBER_OF_PROCESSORS")
           if k in os.environ}
    env.update(PATH=os.path.join(env["SystemRoot"], "System32"), 
               OMP_NUM_THREADS=threads)
    for key in ("APPDATA", "LOCALAPPDATA", "HOME", "USERPROFILE"):
        env[key] = env["TEMP"]
    try:
        proc = subprocess.run(cmd, input=(prompt + "\n").encode("utf-8"),
                              cwd=ROOT, shell=False, env=env, timeout=42,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        if proc.returncode or not proc.stdout.strip():
            raise RuntimeError("本地模型未完成回答")
        raw = proc.stdout.decode("utf-8")
        if "[end of text]" not in raw:
            # Discard any trailing sentence if the generation hit its cap.
            raw = raw[:raw.rfind("。")+1] if "。" in raw else ""
        return raw
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        raise RuntimeError("本地模型暂时不可用") from None


def generate(question: str, snippets: list[str], history: list[dict]) -> str:
    """Generate once. Uses at most two turns and two of six passages, in original order."""
    prompt, evidence = _prompt(question, snippets, history)
    if not prompt:
        return MISSING
    if not _running.acquire(blocking=False):
        raise RuntimeError("本地模型正在处理上一条问题")
    try:
        if not available():
            raise RuntimeError("本地模型或运行组件未通过校验")
        return _ground(_run(prompt), evidence, question)
    finally:
        _running.release()
