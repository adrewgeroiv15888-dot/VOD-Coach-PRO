"""One durable admission per cloud review. No desktop or provider credentials here."""

import hashlib
import json
import os
import sqlite3
import threading
import time
from decimal import ROUND_CEILING, Decimal, InvalidOperation

from fastapi import HTTPException

from . import llm
from .ai_cache import AICache, review_identity
from .object_storage import positive

WINDOW = 30 * 86400
OUTPUT = 4096
MAX_BYTES = 256 * 1024
# Reserve the entire configured upper bound, not an estimated tokenizer count.
INPUT = MAX_BYTES + 4096


def rate(name):
    value = Decimal(os.environ[name])
    if not value.is_finite() or not Decimal(0) < value <= Decimal(1000000):
        raise ValueError
    if value.as_tuple().exponent < -9:
        raise ValueError
    return value


def tariff(model):
    try:
        if not model or os.environ["ZEQUANT_AI_PRICED_MODEL"] != model:
            raise ValueError
        rates = rate("VOD_INPUT_PER_MILLION"), rate("VOD_OUTPUT_PER_MILLION")
        caps = [
            (
                positive("AI_" + scope + "_TOKENS_30D", tokens),
                positive("AI_" + scope + "_MICRO_30D", 0),
            )
            for scope, tokens in (("USER", 6_000_000), ("GLOBAL", 30_000_000))
        ]
        return rates, caps, positive("AI_GLOBAL_REQUESTS_30D", 100)
    except (ValueError, KeyError, InvalidOperation):
        raise HTTPException(503, "Тариф или предел расходов AI не настроен.") from None


def micros(rates, a, b):
    # Prices per million tokens -> integer millionths of a currency unit.
    return int((a * rates[0] + b * rates[1]).to_integral_value(rounding=ROUND_CEILING))


class CoachBudget:
    def __init__(self, connect):
        self.connect = connect
        self.slots = threading.BoundedSemaphore(positive("AI_SLOTS", 2))

    @staticmethod
    def migrate(db):
        columns = {r[1] for r in db.execute("PRAGMA table_info(usage)")}
        for name, kind in (
            ("fingerprint", "TEXT"),
            ("request_key", "TEXT"),
            ("state", "TEXT"),
            ("tokens", "INTEGER"),
            ("micro", "INTEGER"),
            ("review", "TEXT"),
        ):
            if name not in columns:
                db.execute(f"ALTER TABLE usage ADD COLUMN {name} {kind}")
        db.execute("CREATE INDEX IF NOT EXISTS ai_window ON usage(created)")
        db.execute("UPDATE usage SET state='unknown' WHERE state='pending'")

    def review(self, uid, data, model, allowance, key):
        prepared = llm.prepare_demo(data, model)
        payload = prepared[0]
        payload["max_output_tokens"] = OUTPUT
        identity = review_identity(data, "deepseek", model, prepared)
        if not identity:
            raise HTTPException(422, "Нет идентификатора отчёта.")
        fingerprint = AICache.make_key("review", identity)
        request_key = hashlib.sha256(key.encode()).hexdigest() if key else fingerprint
        acquired = False
        try:
            with self.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                now = time.time()
                since = now - WINDOW
                prior = db.execute(
                    """SELECT fingerprint,state,review FROM usage
                    WHERE owner=? AND created>=? AND (request_key=? OR fingerprint=?)
                    ORDER BY request_key=? DESC LIMIT 1""",
                    (uid, since, request_key, fingerprint, request_key),
                ).fetchone()
                if prior:
                    if prior[0] != fingerprint:
                        raise HTTPException(
                            409, "Ключ уже использован для другого разбора."
                        )
                    if prior[1] != "done" or not prior[2]:
                        raise HTTPException(
                            409,
                            "Запрос выполняется или его расход не подтверждён. Повторный вызов заблокирован.",
                        )
                    return {**json.loads(prior[2]), "cache_hit": True}
                secret = os.getenv("VOD_DEEPSEEK_KEY", "").strip()
                if not secret:
                    raise HTTPException(503, "DeepSeek не настроен.")
                rates, caps, global_limit = tariff(model)
                if len(json.dumps(payload, ensure_ascii=False).encode()) > MAX_BYTES:
                    raise HTTPException(
                        413, "Контекст AI слишком велик. Используйте локальный обзор."
                    )
                ceiling = micros(rates, INPUT, OUTPUT)
                for owner, limit, (tokens, money) in zip(
                    (uid, None), (allowance, global_limit), caps, strict=True
                ):
                    n, t, c, unknown = db.execute(
                        """SELECT count(*),coalesce(sum(tokens),0),coalesce(sum(micro),0),
                        count(*) FILTER(WHERE tokens IS NULL OR micro IS NULL OR state='overrun')
                        FROM usage WHERE created>=? AND (? IS NULL OR owner=?)""",
                        (since, owner, owner),
                    ).fetchone()
                    if unknown:
                        raise HTTPException(503, "Нужна сверка расхода AI.")
                    if n >= limit or t + INPUT + OUTPUT > tokens or c + ceiling > money:
                        raise HTTPException(429, "Недостаточно бюджета AI за 30 дней.")
                acquired = self.slots.acquire(False)
                if not acquired:
                    raise HTTPException(429, "Все места AI заняты.")
                row = db.execute(
                    """INSERT INTO usage(owner,created,fingerprint,request_key,state,tokens,micro)
                    VALUES(?,?,?,?,'pending',?,?)""",
                    (uid, now, fingerprint, request_key, INPUT + OUTPUT, ceiling),
                ).lastrowid
            # The transaction has committed. No provider retry on any error.
            token = llm.usage_data.set(None)
            try:
                result = llm.run_demo(prepared, "", model, secret, "deepseek")
                usage = llm.usage_data.get()
                if not isinstance(usage, dict):
                    raise TypeError
                a, b = usage.get("prompt_tokens"), usage.get("completion_tokens")
                if not all(type(v) is int and v > 0 for v in (a, b)):
                    raise ValueError
                if a > INPUT or b > OUTPUT or usage.get("total_tokens", a + b) != a + b:
                    with self.connect() as db:
                        db.execute(
                            "UPDATE usage SET state='overrun' WHERE rowid=?", (row,)
                        )
                    raise ValueError
                cost = micros(rates, a, b)
                encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
            except Exception:  # noqa: BLE001 - never disclose provider errors or retry uncertain spend
                with self.connect() as db:
                    db.execute(
                        "UPDATE usage SET state='unknown' WHERE rowid=? AND state='pending'",
                        (row,),
                    )
                raise HTTPException(
                    502, "Ответ или расход AI не подтверждён. Резерв сохранён."
                ) from None
            finally:
                llm.usage_data.reset(token)
            with self.connect() as db:
                if not db.execute(
                    """UPDATE usage SET state='done',input=?,output=?,cost=?,tokens=?,micro=?,review=?
                    WHERE rowid=? AND state='pending'""",
                    (a, b, cost / 1_000_000, a + b, cost, encoded, row),
                ).rowcount:
                    raise HTTPException(503, "Не удалось подтвердить расход AI.")
            return {**result, "cache_hit": False}
        except (sqlite3.Error, ValueError, TypeError):
            raise HTTPException(
                503, "Ошибка журнала AI. Повторный вызов не выполнялся."
            ) from None
        finally:
            if acquired:
                self.slots.release()
