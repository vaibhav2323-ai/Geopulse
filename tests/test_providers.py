"""The hosted language model: it writes first when the operator set one up, and the local model answers whenever it cannot."""
import json

import pytest
import requests

from terramind import event_store, llm, providers

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["claims", "answered"], "properties": {
    "claims": {"type": "array", "maxItems": 2, "items": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string", "maxLength": 20}, "note": {"type": "string"}}}}, "answered": {"type": "boolean"}}}
GOOD = {"claims": [{"text": "a" * 40, "note": None}, {"text": "b"}, {"text": "c"}], "answered": True}
KEY = "test-key-never-shown"


class Reply:
    def __init__(self, status=200, content=None, headers=None):
        self.status_code, self.headers, self.text = status, headers or {}, f"error with {KEY}"
        self._d = {"model": "openai/gpt-oss-120b", "choices": [{"message": {"content": content if isinstance(content, str) else json.dumps(content)}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 50, "completion_tokens": 9, "total_tokens": 59}}

    ok = property(lambda s: s.status_code == 200)

    def json(self):
        return self._d


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    monkeypatch.setenv("TERRAMIND_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GEOPULSE_AI_PROVIDER", "groq")
    monkeypatch.setenv("GEOPULSE_AI_KEY", KEY)
    providers.GATE.reset()
    calls, answers = [], []

    def post(url, json=None, headers=None, **kw):
        calls.append({"url": url, "body": json, "headers": headers, **kw})
        a = answers.pop(0) if answers else Reply(content=GOOD)
        if isinstance(a, Exception):
            raise a
        return a
    monkeypatch.setattr(providers._session, "post", post)
    local = []
    monkeypatch.setattr(llm, "_post", lambda url, body, timeout: local.append(body) or Reply(content={"claims": [], "answered": False})._d | {"model": "qwen.gguf"})
    yield type("H", (), {"calls": calls, "answers": answers, "local": local})
    providers.GATE.reset()


def ask(text="What changed?"):
    return llm.chat_json("rules", text, SCHEMA)


def test_without_a_key_nothing_leaves_the_server(hosted, monkeypatch):
    monkeypatch.delenv("GEOPULSE_AI_KEY")
    assert ask()[1]["model"] == "qwen.gguf" and not hosted.calls
    assert providers.status()["ready"] is False                  # chosen, but not complete: the health page says so
    monkeypatch.delenv("GEOPULSE_AI_PROVIDER")
    assert providers.status() is None and ask()[0] == {"claims": [], "answered": False} and not hosted.calls


def test_the_answer_has_the_agreed_form_and_strict_mode_is_asked_for(hosted):
    out, info = ask()
    assert out == {"claims": [{"text": "a" * 20}, {"text": "b"}], "answered": True} and info["provider"] == "Groq" and not hosted.local
    b = hosted.calls[0]["body"]
    s = b["response_format"]["json_schema"]
    item = s["schema"]["properties"]["claims"]["items"]
    assert s["strict"] and item["required"] == ["text", "note"] and item["additionalProperties"] is False and "maxItems" not in json.dumps(s)
    assert hosted.calls[0]["url"].startswith("https://api.groq.com/") and hosted.calls[0]["allow_redirects"] is False and b["reasoning_effort"] == "low"


def test_the_same_question_is_answered_from_the_store(hosted):
    ask()
    assert ask()[1]["stored"] and len(hosted.calls) == 1 and ask("Another one")[1].get("stored") is None


@pytest.mark.parametrize("bad", [Reply(429, headers={"retry-after": "30"}), Reply(401), Reply(500), requests.Timeout(), requests.ConnectionError(f"proxy {KEY}")])
def test_every_problem_ends_at_the_local_model(hosted, bad, caplog):
    hosted.answers += [bad, bad]                # both models of the service
    assert ask()[1]["model"] == "qwen.gguf" and len(hosted.calls) == 2
    assert ask("Next")[1]["model"] == "qwen.gguf" and len(hosted.calls) == 2        # it rests before it is asked again
    s = providers.status()
    assert not s["ready"] and s["problem"] and KEY not in json.dumps(s) + caplog.text


def test_the_second_model_steps_in(hosted):
    hosted.answers += [Reply(429)]
    assert ask()[1]["provider"] == "Groq" and [c["body"]["model"] for c in hosted.calls] == list(providers.PROVIDERS["groq"].models)


def test_a_wrong_form_is_tried_once_more_and_never_used(hosted):
    hosted.answers += [Reply(content="no json"), Reply(content=GOOD)]
    assert ask()[0]["answered"] is True and len(hosted.calls) == 2
    hosted.answers += [Reply(content={"claims": "x", "answered": True})] * 4
    assert ask("Other")[1]["model"] == "qwen.gguf"


def test_limits_of_the_free_plan(hosted, monkeypatch):
    monkeypatch.setenv("GEOPULSE_AI_RPD", "2")
    ask("1"), ask("2")
    assert ask("3")[1]["model"] == "qwen.gguf" and len(hosted.calls) == 2 and providers.status()["problem"] == "The requests of today are used up."
    assert providers.usage()["tokens_in"] == 100
    g, p, slept = providers._Gate(), providers.Provider("X", "", ("m",), 2, 99, 1000, False), []
    g.enter(p, "m", 400), g.enter(p, "m", 400)
    with pytest.raises(providers.HostedUnavailable):        # a minute is too long to wait
        g.enter(p, "m", 400, sleep=slept.append)
    with pytest.raises(providers.HostedUnavailable):
        g.enter(p, "m", 5000)
    assert not slept


def test_private_projects_do_not_go_to_a_service_that_learns_from_them(hosted, monkeypatch):
    monkeypatch.setenv("GEOPULSE_AI_PROVIDER", "gemini")
    token = event_store.PROJECT.set("p_secret")
    try:
        assert ask()[1]["model"] == "qwen.gguf" and not hosted.calls
        monkeypatch.setenv("GEOPULSE_AI_PROVIDER", "groq")
        assert ask()[1]["provider"] == "Groq"
    finally:
        event_store.PROJECT.reset(token)


def test_an_address_without_encryption_is_refused(hosted, monkeypatch):
    monkeypatch.setenv("GEOPULSE_AI_URL", "http://example.org/v1")
    assert ask()[1]["model"] == "qwen.gguf" and not hosted.calls


def test_the_key_can_come_from_a_file(hosted, monkeypatch, tmp_path):
    (tmp_path / "k").write_text("from-file\n")
    monkeypatch.setenv("GEOPULSE_AI_KEY_FILE", str(tmp_path / "k"))
    ask()
    assert hosted.calls[0]["headers"]["Authorization"] == "Bearer from-file"
