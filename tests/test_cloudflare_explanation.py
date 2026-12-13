import json

from services.api.integrations import explanations
from services.api.integrations.explanations import (
    CloudflareExplanation,
    allowed_packet,
    local_explanation,
)
from services.api.integrations.http import JsonReply
from services.api.settings import CloudflareModel


def test_cloudflare_sends_only_allowed_facts_and_rejects_untraceable_evidence(
    monkeypatch,
):
    calls = []

    def fake_request(url, **kwargs):
        calls.append((url, kwargs))
        return JsonReply(
            200,
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "summary": "Синтетический ответ",
                                    "positive_evidence": [
                                        {
                                            "text": "Неизвестное основание",
                                            "evidence_ids": ["f8"],
                                        }
                                    ],
                                    "concerns": [],
                                    "missing_information": [],
                                    "caveat": "Решение принимает специалист",
                                }
                            )
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(explanations, "request_json", fake_request)
    packet = allowed_packet(
        "match",
        "installation",
        {
            "skill_score": 0.785,
            "phone": "+7-555-555-55-55",
            "resume_text": "private résumé text",
            "salary": 123456,
        },
        {"Q": 0.6521, "candidate_name": "synthetic private name"},
        {"skill_score": 0.0532, "resume_text": 0.6},
    )
    local = local_explanation(packet)
    provider = CloudflareExplanation(
        "synthetic-account", "test", "Bearer synthetic", CloudflareModel.GEMMA_4
    )
    answer = provider.explain(packet, local)
    assert answer.source == "local"
    assert answer.fallback_reason == "invalid_gateway_response"
    assert answer.explanation == local
    assert len(calls) == 1
    _, request = calls[0]
    assert request["headers"]["cf-aig-collect-log-payload"] == "false"
    assert request["headers"]["cf-aig-skip-cache"] == "true"
    assert request["body"]["response_format"] == {"type": "json_object"}
    assert request["body"]["max_completion_tokens"] == 600
    prompt = request["body"]["messages"][0]["content"]
    assert "missing_information — массив строк" in prompt
    assert "Q — прогноз качества найма" in prompt
    sent = json.loads(request["body"]["messages"][1]["content"])
    assert sent == packet
    assert sent["facts"] == [
        {"fact_id": "f1", "field": "skill_score", "value": 0.79, "shap_q": 0.053}
    ]
    assert sent["predictions"] == {"Q": 0.65}
    assert "private" not in json.dumps(sent)
    assert "salary" not in json.dumps(sent)
