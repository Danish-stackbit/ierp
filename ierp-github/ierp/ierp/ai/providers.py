"""Manajer penyedia AI: banyak penyedia, banyak model, fallback otomatis.

Semua penyedia di bawah ini memakai endpoint chat completions yang kompatibel OpenAI,
sehingga satu klien HTTP cukup. Kunci API hanya dibaca dari environment variable.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
from dataclasses import dataclass, field

import requests

from ierp import config, db

COOLDOWN_SECONDS = {
    "RATE_LIMITED": 900,
    "AUTH_ERROR": 6 * 3600,
    "INVALID_MODEL": 3600,
    "SERVER_ERROR": 300,
    "TIMEOUT": 180,
    "CONNECTION_ERROR": 300,
    "BAD_RESPONSE": 600,
    "UNKNOWN": 120,
}

RETRYABLE = {"SERVER_ERROR", "TIMEOUT", "CONNECTION_ERROR"}

TIME_BUDGET_SECONDS = int(os.getenv("IERP_AI_TIME_BUDGET", "120"))

PROFILE_PARAMS = {
    "FAST_SUMMARY": {"temperature": 0.2, "max_tokens": 700},
    "DEEP_RESEARCH": {"temperature": 0.3, "max_tokens": 3500},
    "STRUCTURED_EXTRACTION": {"temperature": 0.0, "max_tokens": 1200},
    "LONG_REPORT": {"temperature": 0.35, "max_tokens": 4000},
    "GENERAL_ANALYSIS": {"temperature": 0.3, "max_tokens": 2000},
}


@dataclass
class Attempt:
    provider: str
    model: str
    status: str
    http_status: int | None = None
    error: str = ""
    latency_ms: int = 0


@dataclass
class AIResult:
    ok: bool
    text: str = ""
    provider: str = ""
    model: str = ""
    status: str = ""
    error: str = ""
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def label(self) -> str:
        if self.ok:
            return f"{self.provider} / {self.model}"
        return "non-AI (template)"


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso_plus(seconds: int) -> str:
    return (_utcnow() + dt.timedelta(seconds=seconds)).replace(microsecond=0).isoformat()


def api_key_for(provider_row) -> str:
    return os.getenv(provider_row["api_key_env"] or "", "").strip()


def list_providers(path=None) -> list[dict]:
    with db.session(path) as conn:
        rows = conn.execute("SELECT * FROM ai_providers ORDER BY priority ASC, name ASC").fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["models"] = db.provider_models(row)
        item["api_key_present"] = bool(api_key_for(row))
        item["available"] = is_available(row)
        result.append(item)
    return result


def is_available(row) -> bool:
    if not int(row["enabled"] or 0):
        return False
    if not api_key_for(row):
        return False
    until = row["rate_limited_until"]
    if until:
        try:
            if dt.datetime.fromisoformat(until) > _utcnow():
                return False
        except ValueError:
            pass
    return True


def update_provider(name: str, path=None, **fields) -> None:
    allowed = {"enabled", "priority", "models", "base_url", "api_key_env", "notes", "status"}
    sets, values = [], []
    for key, value in fields.items():
        if key not in allowed:
            continue
        if key == "models" and isinstance(value, (list, tuple)):
            value = json.dumps(list(value), ensure_ascii=False)
        sets.append(f"{key}=?")
        values.append(value)
    if not sets:
        return
    sets.append("updated_at=?")
    values.extend([db.now_iso(), name])
    with db.session(path) as conn:
        conn.execute(f"UPDATE ai_providers SET {', '.join(sets)} WHERE name=?", values)


def _log_attempt(conn, result: Attempt, profile: str, category: str | None) -> None:
    conn.execute(
        """INSERT INTO ai_request_logs(provider, model, profile, status, http_status, error, latency_ms, category, created_at)
        VALUES(?,?,?,?,?,?,?,?,?)""",
        (result.provider, result.model, profile, result.status, result.http_status,
         result.error[:500], result.latency_ms, category, db.now_iso()),
    )


def candidates(conn, profile: str, path=None) -> list[tuple[dict, str]]:
    """Urutan kandidat: preferensi manual (jika ada) lalu prioritas otomatis."""
    pref = db.get_profile_config(profile, path=path)
    rows = conn.execute("SELECT * FROM ai_providers ORDER BY priority ASC, name ASC").fetchall()
    ordered: list[tuple[dict, str]] = []

    def add(row, models: list[str]):
        for model in models:
            if model.strip():
                ordered.append((dict(row), model.strip()))

    if pref.get("mode") == "manual" and pref.get("provider"):
        for row in rows:
            if row["name"] == pref["provider"]:
                models = [pref["model"]] if pref.get("model") else db.provider_models(row)
                add(row, [m for m in models if m])
                break
    for row in rows:
        add(row, db.provider_models(row))

    filtered, seen = [], set()
    for row, model in ordered:
        key = (row["name"], model)
        if key in seen:
            continue
        seen.add(key)
        if not int(row["enabled"] or 0) or not api_key_for(row):
            continue
        until = row["rate_limited_until"]
        if until:
            try:
                if dt.datetime.fromisoformat(until) > _utcnow():
                    continue
            except ValueError:
                pass
        filtered.append((row, model))
    return filtered


def _classify_status(status_code: int | None) -> str:
    if status_code == 429:
        return "RATE_LIMITED"
    if status_code in (401, 403):
        return "AUTH_ERROR"
    if status_code in (400, 404, 422):
        return "INVALID_MODEL"
    if status_code in (500, 502, 503, 504):
        return "SERVER_ERROR"
    return "UNKNOWN"


def _post_chat(base_url: str, key: str, model: str, messages: list[dict],
               params: dict, timeout: int = 90):
    url = base_url.rstrip("/") + "/chat/completions"
    response = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": config.USER_AGENT,
        },
        json={
            "model": model,
            "messages": messages,
            "temperature": params.get("temperature", 0.3),
            "max_tokens": params.get("max_tokens", 2000),
        },
        timeout=timeout,
    )
    return response


def _extract_text(response) -> str:
    payload = response.json()
    choices = payload.get("choices") or []
    if not choices:
        raise ValueError("respons tanpa 'choices'")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, list):  # sebagian penyedia mengembalikan list bagian
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    text = (content or "").strip()
    if not text:
        raise ValueError("respons kosong")
    return text


def chat(messages: list[dict], profile: str = "GENERAL_ANALYSIS",
         path=None, category: str | None = None, timeout: int = 90) -> AIResult:
    """Kirim permintaan dengan fallback berurutan di seluruh penyedia dan model."""
    params = PROFILE_PARAMS.get(profile, PROFILE_PARAMS["GENERAL_ANALYSIS"])
    attempts: list[Attempt] = []
    with db.session(path) as conn:
        chain = candidates(conn, profile, path=path)
        if not chain:
            keyed = [
                row for row in conn.execute("SELECT * FROM ai_providers WHERE enabled=1").fetchall()
                if api_key_for(row)
            ]
            if keyed:
                attempts.append(Attempt("none", "-", "ALL_COOLDOWN",
                                        error="Semua penyedia dengan kunci API sedang cooldown"))
                return AIResult(False, status="ALL_COOLDOWN",
                                error="Semua penyedia AI sedang dalam masa cooldown (rate limit atau "
                                      "kesalahan sebelumnya). Coba lagi nanti; mode non-AI tetap aktif.",
                                attempts=attempts)
            attempts.append(Attempt("none", "-", "NO_PROVIDER", error="Tidak ada penyedia aktif dengan kunci API"))
            return AIResult(False, status="NO_PROVIDER",
                            error="Tidak ada penyedia AI aktif. Sistem memakai mode non-AI.",
                            attempts=attempts)
        blocked_providers: set[str] = set()
        deadline = time.monotonic() + TIME_BUDGET_SECONDS
        for provider, model in chain:
            name = provider["name"]
            if name in blocked_providers:
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 5:
                attempts.append(Attempt(name, model, "TIME_BUDGET", None,
                                        "Batas waktu total tercapai; kandidat lain dilewati"))
                break
            for try_index in range(2):
                started = time.monotonic()
                try:
                    response = _post_chat(provider["base_url"], api_key_for(provider),
                                          model, messages, params,
                                          timeout=min(timeout, max(10, int(remaining))))
                    latency = int((time.monotonic() - started) * 1000)
                    if response.status_code == 200:
                        try:
                            text = _extract_text(response)
                        except (ValueError, json.JSONDecodeError) as exc:
                            attempt = Attempt(name, model, "BAD_RESPONSE", 200, str(exc), latency)
                            attempts.append(attempt)
                            _log_attempt(conn, attempt, profile, category)
                            conn.commit()
                            break
                        attempt = Attempt(name, model, "SUCCESS", 200, "", latency)
                        attempts.append(attempt)
                        _log_attempt(conn, attempt, profile, category)
                        conn.execute(
                            "UPDATE ai_providers SET last_success=?, last_error=NULL, status='ok', "
                            "rate_limited_until=NULL, updated_at=? WHERE name=?",
                            (db.now_iso(), db.now_iso(), name),
                        )
                        conn.commit()
                        return AIResult(True, text=text, provider=name, model=model,
                                        status="SUCCESS", attempts=attempts)

                    status = _classify_status(response.status_code)
                    detail = response.text[:400].replace("\n", " ")
                    attempt = Attempt(name, model, status, response.status_code, detail, latency)
                    attempts.append(attempt)
                    _log_attempt(conn, attempt, profile, category)
                    cooldown = COOLDOWN_SECONDS.get(status, 120)
                    conn.execute(
                        "UPDATE ai_providers SET last_error=?, status=?, rate_limited_until=?, updated_at=? WHERE name=?",
                        (f"{response.status_code}: {detail[:300]}", status.lower(),
                         _iso_plus(cooldown), db.now_iso(), name),
                    )
                    conn.commit()
                    if status in ("RATE_LIMITED", "AUTH_ERROR"):
                        blocked_providers.add(name)
                        break
                    if status == "SERVER_ERROR" and try_index == 0:
                        time.sleep(2)
                        continue
                    break
                except requests.Timeout as exc:
                    latency = int((time.monotonic() - started) * 1000)
                    attempt = Attempt(name, model, "TIMEOUT", None, str(exc), latency)
                    attempts.append(attempt)
                    _log_attempt(conn, attempt, profile, category)
                    conn.execute(
                        "UPDATE ai_providers SET last_error=?, status='timeout', rate_limited_until=?, updated_at=? WHERE name=?",
                        (str(exc)[:300], _iso_plus(COOLDOWN_SECONDS["TIMEOUT"]), db.now_iso(), name),
                    )
                    conn.commit()
                    break
                except (requests.ConnectionError, requests.RequestException) as exc:
                    latency = int((time.monotonic() - started) * 1000)
                    attempt = Attempt(name, model, "CONNECTION_ERROR", None, str(exc), latency)
                    attempts.append(attempt)
                    _log_attempt(conn, attempt, profile, category)
                    conn.execute(
                        "UPDATE ai_providers SET last_error=?, status='connection_error', updated_at=? WHERE name=?",
                        (str(exc)[:300], db.now_iso(), name),
                    )
                    conn.commit()
                    break
                except Exception as exc:  # jaring pengaman: jangan hentikan aplikasi
                    latency = int((time.monotonic() - started) * 1000)
                    attempt = Attempt(name, model, "UNKNOWN", None, f"{type(exc).__name__}: {exc}", latency)
                    attempts.append(attempt)
                    _log_attempt(conn, attempt, profile, category)
                    conn.commit()
                    break

    last_error = attempts[-1].error if attempts else "Semua model gagal"
    return AIResult(False, status="ALL_FAILED",
                    error=f"Semua penyedia/model gagal. Kesalahan terakhir: {last_error}",
                    attempts=attempts)


def fetch_models(provider_row) -> tuple[list[str], str]:
    """Ambil daftar model langsung dari endpoint /models penyedia (jika tersedia)."""
    url = str(provider_row["base_url"]).rstrip("/") + "/models"
    headers = {"User-Agent": config.USER_AGENT}
    key = api_key_for(provider_row)
    if key:
        headers["Authorization"] = f"Bearer {key}"
    try:
        response = requests.get(url, headers=headers, timeout=25)
    except requests.RequestException as exc:
        return [], f"koneksi gagal: {exc}"
    if response.status_code == 404:
        return [], "endpoint /models tidak tersedia; periksa dokumentasi penyedia"
    if response.status_code != 200:
        return [], f"HTTP {response.status_code}: {response.text[:160]}"
    try:
        payload = response.json()
    except json.JSONDecodeError:
        return [], "respons bukan JSON"
    models = sorted(str(item.get("id")) for item in payload.get("data", []) if item.get("id"))
    return models, ""


def recent_logs(limit: int = 50, path=None) -> list[dict]:
    with db.session(path) as conn:
        rows = conn.execute(
            "SELECT * FROM ai_request_logs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def reset_cooldowns(path=None) -> None:
    with db.session(path) as conn:
        conn.execute("UPDATE ai_providers SET rate_limited_until=NULL, status='unknown', last_error=NULL")
        conn.commit()
