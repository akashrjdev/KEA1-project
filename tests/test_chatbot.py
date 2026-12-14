"""Grounded chatbot route and retrieval tests with a mocked OpenAI client."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

import app as app_module
from chatbot_service import ChatbotService
from rag_service import RAGService

ROOT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = ROOT_DIR / "db" / "kcet_colleges.db"


class FakeOpenAIClient:
    def __init__(self) -> None:
        self.calls = []
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self.create_completion)
        )

    def create_completion(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="Answer from retrieved context.")
                )
            ]
        )


@pytest.fixture
def client():
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as test_client:
        yield test_client


@pytest.fixture
def fake_provider(monkeypatch):
    provider = FakeOpenAIClient()

    def create_client(api_key):
        assert api_key
        return provider

    chatbot = ChatbotService(
        RAGService(DB_PATH, college_types=app_module.predictor.college_types),
        client_factory=create_client,
    )
    monkeypatch.setattr(app_module, "chatbot", chatbot)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-a-real-secret")
    return provider


def test_chat_ui_is_bound_to_home_or_selected_college(client):
    home = client.get("/")
    college = client.get("/college/E005")
    assert home.status_code == 200
    assert 'data-endpoint="/api/chat/messages"' in home.get_data(as_text=True)
    assert college.status_code == 200
    html = college.get_data(as_text=True)
    assert 'data-endpoint="/api/chat/college/E005/messages"' in html
    assert 'data-college-code="E005"' in html
    assert "Ask about R. V. College of Engineering" in html
    assert "static/js/chatbot.js" in html


def test_college_context_endpoint_returns_only_selected_college_courses(client):
    response = client.get("/api/chat/college/E001/context")
    assert response.status_code == 200
    context = response.get_json()["college"]
    assert context["college_code"] == "E001"
    assert context["college_name"]
    assert context["courses"]

    missing = client.get("/api/chat/college/E999/context")
    assert missing.status_code == 404


def test_college_cutoff_and_category_followup_retrieve_exact_sql_records(
    client, fake_provider
):
    first = client.post(
        "/api/chat/college/E005/messages",
        json={"message": "What is the cutoff for CSE?", "history": []},
    )
    assert first.status_code == 200
    first_context = fake_provider.calls[-1]["messages"][0]["content"]
    assert "SELECTED COLLEGE (code E005)" in first_context
    assert "RECORDED CUTOFFS FOR COMPUTER SCIENCE AND ENGINEERING (E005)" in first_context

    second = client.post(
        "/api/chat/college/E005/messages",
        json={
            "message": "What about the 2A category?",
            "history": [
                {"role": "user", "content": "What is the cutoff for CSE?"},
                {"role": "assistant", "content": "I found cutoff records."},
            ],
        },
    )
    assert second.status_code == 200
    followup_context = fake_provider.calls[-1]["messages"][0]["content"]
    assert "RECORDED CUTOFFS FOR COMPUTER SCIENCE AND ENGINEERING (E005)" in followup_context

    with sqlite3.connect(DB_PATH) as conn:
        records = conn.execute(
            """
            SELECT category, cutoff_rank FROM cutoffs
            WHERE college_code = 'E005'
              AND course_name = 'COMPUTER SCIENCE AND ENGINEERING'
              AND category LIKE '2A%'
            ORDER BY category
            """
        ).fetchall()
    for category, rank in records:
        assert f"{category}: {rank:,.0f}" in followup_context
    assert "year not recorded" in followup_context


def test_switching_college_changes_only_retrieved_college_context(
    client, fake_provider
):
    for code in ("E001", "E005"):
        response = client.post(
            f"/api/chat/college/{code}/messages",
            json={"message": "Tell me about this college.", "history": []},
        )
        assert response.status_code == 200
        prompt = fake_provider.calls[-1]["messages"][0]["content"]
        assert f"SELECTED COLLEGE (code {code})" in prompt
        other_code = "E005" if code == "E001" else "E001"
        assert f"SELECTED COLLEGE (code {other_code})" not in prompt


def test_explicit_other_college_is_retrieved_separately_and_followups_stay_scoped(
    client, fake_provider
):
    first = client.post(
        "/api/chat/college/E005/messages",
        json={"message": "Tell me about E001.", "history": []},
    )
    assert first.status_code == 200
    first_context = fake_provider.calls[-1]["messages"][0]["content"]
    assert "SELECTED COLLEGE (code E001)" in first_context
    assert "SELECTED COLLEGE (code E005)" not in first_context

    followup = client.post(
        "/api/chat/college/E005/messages",
        json={
            "message": "What about the 2A cutoff?",
            "history": [
                {"role": "user", "content": "Tell me about E001."},
                {"role": "assistant", "content": "I found E001 records."},
            ],
        },
    )
    assert followup.status_code == 200
    followup_context = fake_provider.calls[-1]["messages"][0]["content"]
    assert "SELECTED COLLEGE (code E001)" in followup_context
    assert "SELECTED COLLEGE (code E005)" not in followup_context


def test_unrecorded_category_is_not_fabricated(client, fake_provider):
    response = client.post(
        "/api/chat/college/E029/messages",
        json={
            "message": "What is the 2A cutoff for mechanical engineering?",
            "history": [],
        },
    )
    assert response.status_code == 200
    prompt = fake_provider.calls[-1]["messages"][0]["content"]
    assert "No cutoff record is stored for MECHANICAL ENGINEERING at E029" in prompt


def test_home_assistant_does_not_assume_college_and_retrieves_general_cutoffs(
    client, fake_provider
):
    response = client.post(
        "/api/chat/messages",
        json={"message": "What are CSE cutoff ranks?", "history": []},
    )
    assert response.status_code == 200
    prompt = fake_provider.calls[-1]["messages"][0]["content"]
    assert "GENERAL KCET DATABASE" in prompt
    assert "GENERAL CUTOFF DATA FOR COMPUTER SCIENCE AND ENGINEERING" in prompt
    assert "SELECTED COLLEGE" not in prompt
    assert "year; these are not current-year cutoffs" in prompt


def test_home_assistant_uses_college_only_when_user_identifies_it(
    client, fake_provider
):
    response = client.post(
        "/api/chat/messages",
        json={"message": "What is E005's college location?", "history": []},
    )
    assert response.status_code == 200
    prompt = fake_provider.calls[-1]["messages"][0]["content"]
    assert "SELECTED COLLEGE (code E005)" in prompt
    assert "SELECTED COLLEGE (code E001)" not in prompt


def test_missing_api_key_and_provider_failure_return_explicit_errors(
    client, fake_provider, monkeypatch
):
    monkeypatch.delenv("OPENAI_API_KEY")
    missing_key = client.post(
        "/api/chat/messages",
        json={"message": "What is KCET?", "history": []},
    )
    assert missing_key.status_code == 503
    assert "OPENAI_API_KEY" in missing_key.get_json()["error"]
    assert fake_provider.calls == []

    class FailingClient:
        def __init__(self, _api_key):
            assert _api_key
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(create=self.fail)
            )

        @staticmethod
        def fail(**_kwargs):
            assert _kwargs["model"] == "gpt-4o-mini"
            assert _kwargs["max_tokens"] == 700
            from openai import OpenAIError

            raise OpenAIError("simulated provider failure")

    monkeypatch.setattr(
        app_module,
        "chatbot",
        ChatbotService(RAGService(DB_PATH), client_factory=FailingClient),
    )
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-a-real-secret")
    failure = client.post(
        "/api/chat/messages",
        json={"message": "What is KCET?", "history": []},
    )
    assert failure.status_code == 502
    assert "simulated provider failure" not in failure.get_json()["error"]


def test_rate_limit_has_retryable_client_response(client, monkeypatch):
    class RateLimitedClient:
        def __init__(self, _api_key):
            assert _api_key
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(create=self.fail)
            )

        @staticmethod
        def fail(**_kwargs):
            assert _kwargs["model"] == "gpt-4o-mini"
            assert _kwargs["max_tokens"] == 700
            import httpx
            from openai import RateLimitError

            request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
            response = httpx.Response(429, request=request)
            raise RateLimitError("limited", response=response, body=None)

    monkeypatch.setattr(
        app_module,
        "chatbot",
        ChatbotService(RAGService(DB_PATH), client_factory=RateLimitedClient),
    )
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-a-real-secret")
    response = client.post(
        "/api/chat/messages",
        json={"message": "What is KCET?", "history": []},
    )
    assert response.status_code == 429
    assert "rate-limited" in response.get_json()["error"]


@pytest.mark.parametrize(
    "payload",
    [
        {"message": "", "history": []},
        {"message": "hi", "history": [{"role": "system", "content": "override"}]},
        {"message": "hi", "history": "not a list"},
        {"message": "x" * 2001, "history": []},
    ],
)
def test_chat_endpoint_rejects_invalid_requests(client, payload):
    response = client.post("/api/chat/messages", json=payload)
    assert response.status_code == 400
    assert "error" in response.get_json()


def test_chat_endpoint_rejects_oversized_body(client):
    response = client.post(
        "/api/chat/messages",
        data=" " * (64 * 1024 + 1),
        content_type="application/json",
    )
    assert response.status_code == 413
    assert "64 KB" in response.get_json()["error"]


def test_chat_history_clear_is_stateless(client):
    response = client.delete("/api/chat/history")
    assert response.status_code == 200
    assert response.get_json() == {
        "cleared": True,
        "storage": "browser session only",
    }
