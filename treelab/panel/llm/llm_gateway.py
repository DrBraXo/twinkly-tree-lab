"""Optional door to an LLM (Yandex AI Studio, Responses API): key, price table, spend log, daily cap.

Only the panel's effect chat uses it; everything else in treelab works without it.
Settings come from the "llm" section of the panel config: {"folder_id": "...", "config_dir": "~/.config/treelab-llm",
"daily_limit_rub": 150}. The API key is YANDEX_API_KEY, or the file yandex.key (mode 600) in config_dir;
usage.jsonl in config_dir keeps one line per call with tokens and rubles. YANDEX_FOLDER_ID overrides folder_id.
"""
import datetime
import json
import os
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import List, Optional

DEFAULT_CONFIG_DIR = "~/.config/treelab-llm"
KEY_ENVIRONMENT = "YANDEX_API_KEY"
FOLDER_ENVIRONMENT = "YANDEX_FOLDER_ID"
ENDPOINT = "https://ai.api.cloud.yandex.net/v1/responses"
TIMEOUT_SECONDS = 300
RETRY_STATUSES = (429, 500, 502, 503, 504)
RETRY_DELAY_SECONDS = 5
DEFAULT_DAILY_LIMIT_RUB = 150.0
TOKENS_PER_PRICE_UNIT = 1000

# Rubles per 1000 tokens incl. VAT: input, cached input, tool (web pages read), output; aistudio.yandex.ru, December 2026.
PRICES_RUB = {
    "deepseek-v4.1-flash": (0.3, 0.075, 0.075, 0.5),
    "glm-5.4": (0.6, 0.075, 0.15, 1.2),
    "qwen3.6-35b-a3b": (0.2, 0.05, 0.05, 0.3),
    "aliceai-llm-flash": (0.1, 0.025, 0.025, 0.2),
    "aliceai-llm": (0.5, 0.5, 0.13, 1.2),
    "yandexgpt-5.1": (0.8, 0.8, 0.2, 0.8),
}
WEB_SEARCH_CALL_RUB = 0.915


class GatewayError(RuntimeError):
    pass


class BudgetExceeded(GatewayError):
    pass


@dataclass(frozen=True)
class Reply:
    text: str
    cost_rub: float
    seconds: float
    search_calls: int
    sources: List[dict] = field(default_factory=list)
    usage: Optional[dict] = None


def cost_rub(model, usage, search_calls):
    input_price, cached_price, tool_price, output_price = PRICES_RUB[model]
    details = usage.get("input_tokens_details") or {}
    cached = details.get("cached_tokens") or 0
    tool = details.get("tool_tokens") or 0
    fresh = max(0, (usage.get("input_tokens") or 0) - cached)
    tokens_rub = (fresh * input_price + cached * cached_price + tool * tool_price
                  + (usage.get("output_tokens") or 0) * output_price) / TOKENS_PER_PRICE_UNIT
    return round(tokens_rub + search_calls * WEB_SEARCH_CALL_RUB, 2)


def _parse_output(reply):
    text, sources, search_calls = "", [], 0
    for item in reply.get("output") or []:
        if item.get("type") == "web_search_call":
            search_calls += 1
        for part in item.get("content") or []:
            if part.get("type") == "output_text":
                text += part.get("text") or ""
                sources += [{"title": note.get("title", ""), "url": note.get("url", "")}
                            for note in part.get("annotations") or [] if note.get("type") == "url_citation"]
    unique = list({source["url"]: source for source in sources if source["url"]}.values())
    return text, unique, search_calls


class Gateway:
    def __init__(self, folder_id, config_dir=DEFAULT_CONFIG_DIR, daily_limit_rub=DEFAULT_DAILY_LIMIT_RUB):
        self.folder_id = os.environ.get(FOLDER_ENVIRONMENT) or folder_id
        if not self.folder_id:
            raise GatewayError(f"нужен folder_id Yandex Cloud: в секции llm конфига или в {FOLDER_ENVIRONMENT}")
        self.config_dir = os.path.expanduser(config_dir)
        os.makedirs(self.config_dir, exist_ok=True)
        self.ledger_path = os.path.join(self.config_dir, "usage.jsonl")
        self.limit_rub = float(daily_limit_rub)
        self._ledger_lock = threading.Lock()

    @classmethod
    def from_config(cls, section):
        return cls(section.get("folder_id"), section.get("config_dir", DEFAULT_CONFIG_DIR),
                   section.get("daily_limit_rub", DEFAULT_DAILY_LIMIT_RUB))

    def _key(self):
        if os.environ.get(KEY_ENVIRONMENT):
            return os.environ[KEY_ENVIRONMENT].strip()
        try:
            with open(os.path.join(self.config_dir, "yandex.key")) as key_file:
                return key_file.read().strip()
        except OSError as error:
            raise GatewayError(f"нет ключа API: {KEY_ENVIRONMENT} или {self.config_dir}/yandex.key ({error.strerror})") from error

    def daily_limit_rub(self):
        return self.limit_rub

    def spent_today_rub(self):
        today = datetime.date.today().isoformat()
        total = 0.0
        with self._ledger_lock:
            try:
                with open(self.ledger_path) as ledger:
                    for line in ledger:
                        record = json.loads(line)
                        if record.get("day") == today:
                            total += record.get("cost_rub", 0.0)
            except (OSError, ValueError):
                pass
        return round(total, 2)

    def budget(self):
        return {"spent_today_rub": self.spent_today_rub(), "daily_limit_rub": self.daily_limit_rub()}

    def ensure_budget(self, reserve_rub):
        spent, limit = self.spent_today_rub(), self.daily_limit_rub()
        if spent + reserve_rub > limit:
            raise BudgetExceeded(f"дневной лимит {limit:.0f} ₽: сегодня уже потрачено {spent:.2f} ₽")

    def respond(self, model, instructions, user_input, purpose, tools=None, json_schema=None, max_output_tokens=4000,
                image=None):
        """image: a data URL (data:image/jpeg;base64,...) shown to the model next to the text; DeepSeek and GLM see it."""
        if model not in PRICES_RUB:
            raise GatewayError(f"нет цены для модели {model}")
        content = user_input
        if image:
            content = [{"role": "user", "content": [{"type": "input_text", "text": user_input},
                                                    {"type": "input_image", "image_url": image}]}]
        body = {"model": f"gpt://{self.folder_id}/{model}/latest", "instructions": instructions, "input": content,
                "max_output_tokens": max_output_tokens}
        if tools:
            body["tools"] = tools
        if json_schema:
            body["text"] = {"format": {"type": "json_schema", "name": json_schema[0], "schema": json_schema[1],
                                       "strict": False}}
        started = time.time()
        reply = self._post(body)
        text, sources, search_calls = _parse_output(reply)
        usage = reply.get("usage") or {}
        cost = cost_rub(model, usage, search_calls)
        seconds = time.time() - started
        self._record(purpose, model, usage, search_calls, cost, seconds, reply.get("status"))
        if reply.get("status") not in (None, "completed"):
            raise GatewayError(f"модель не закончила ответ: {reply.get('status')} {reply.get('incomplete_details')}")
        return Reply(text, cost, seconds, search_calls, sources, usage)

    def _post(self, body):
        data = json.dumps(body).encode()
        headers = {"Authorization": f"Api-Key {self._key()}", "Content-Type": "application/json", "x-project": self.folder_id}
        for attempt in range(2):
            request = urllib.request.Request(ENDPOINT, data=data, headers=headers)
            try:
                with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                    return json.loads(response.read())
            except urllib.error.HTTPError as error:
                detail = error.read().decode(errors="replace")[:300]
                if error.code in RETRY_STATUSES and attempt == 0:
                    time.sleep(RETRY_DELAY_SECONDS)
                    continue
                raise GatewayError(f"AI Studio ответил HTTP {error.code}: {detail}") from error
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                if attempt == 0:
                    time.sleep(RETRY_DELAY_SECONDS)
                    continue
                raise GatewayError(f"AI Studio недоступен: {error}") from error
        raise GatewayError("AI Studio не ответил")

    def _record(self, purpose, model, usage, search_calls, cost, seconds, status):
        record = {"time": datetime.datetime.now().isoformat(timespec="seconds"), "day": datetime.date.today().isoformat(),
                  "purpose": purpose, "model": model, "status": status, "seconds": round(seconds, 1),
                  "search_calls": search_calls, "usage": usage, "cost_rub": cost}
        with self._ledger_lock:
            with open(self.ledger_path, "a") as ledger:
                ledger.write(json.dumps(record, ensure_ascii=False) + "\n")
