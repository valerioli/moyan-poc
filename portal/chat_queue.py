"""Keep slow Q&A requests out of the public relay's short request window."""
import hashlib
import json
import secrets
import threading
import time
from dataclasses import dataclass, field

import assistant
import questions
import screening

WAIT_SECONDS = 4.0
KEEP_SECONDS = 150
_LOCK = threading.Lock()
_jobs = {}


@dataclass
class Job:
    fingerprint: bytes
    ready: threading.Event = field(default_factory=threading.Event)
    result: tuple = None


def _error(reason, message, code=503):
    return code, {"error": message, "reason": reason}, None


def respond(question, history, timeout):
    start = time.monotonic()
    try:
        notes = questions.notes(question, history) or screening.general_context(question)
        reply = assistant.answer(question, notes, history, timeout=timeout)
        if not isinstance(reply, str) or not reply.strip():
            raise RuntimeError("empty")
        return 200, {"answer": reply.strip(), "engine": "cloud"}, None
    except TimeoutError:
        result = _error("slow", "在线回答等待超时")
    except OSError:
        result = _error("connection", "中心暂时连不上问答服务")
    except RuntimeError as exc:
        result = {
            "provider-429": _error("busy", "在线问答服务繁忙"),
            "provider-401": _error("config", "在线问答授权需要检查"),
            "provider-403": _error("config", "在线问答授权需要检查"),
            "provider-402": _error("credit", "在线问答额度不足"),
            "empty": _error("empty", "在线服务没有返回正文"),
        }.get(str(exc), _error("provider", "在线服务未能完成回答"))
    except Exception:
        result = _error("format", "在线回复暂时无法读取")
    # Keep prompts, credentials, answers, account identifiers and upstream bodies out of logs.
    print("Q&A", result[1]["reason"], round(time.monotonic() - start, 2), flush=True)
    return result


def _expire(key, job):
    with _LOCK:
        if _jobs.get(key) is job:
            del _jobs[key]


def _run(job, q, messages):
    try:
        job.result = respond(q, messages, 52)
    finally:
        job.ready.set()


def owner(actor, token, pid, rid):
    # A logged-in browser must retain both the same account and the same session.
    return actor, hashlib.sha256((token or "").encode()).digest(), pid, rid


def request(key, q=None, history=None):
    """Only the first submission starts generation. Reads never call the provider."""
    query = q is not None
    if query:
        fingerprint = hashlib.sha256(json.dumps([q, history], sort_keys=True).encode()).digest()
    with _LOCK:
        job = _jobs.get(key)
        if job is None:
            if not query:
                return _error("gone", "本次回答已过期或未送达", 404)
            if not assistant.reserve_chat(key[0]):
                return _error("limit", "在线回答已达用量上限", 429)
            job = _jobs[key] = Job(fingerprint)
            cleanup = threading.Timer(KEEP_SECONDS, _expire, args=(key, job))
            cleanup.daemon = True
            cleanup.start()
            threading.Thread(target=_run, args=(job, q, history), daemon=True).start()
        elif query and not secrets.compare_digest(job.fingerprint, fingerprint):
            return _error("conflict", "问题已变更，请重新提问", 409)
    if job.ready.wait(WAIT_SECONDS):
        return job.result or _error("provider", "在线服务未能完成回答")
    return 202, {"pending": True}, None
