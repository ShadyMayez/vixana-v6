from __future__ import annotations

import pytest

from backend.automl.v6 import tier_c_campaign


def test_successor_token_count_fails_without_exact_tokenizer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tier_c_campaign, "get_qwen_tokenizer", lambda: None)
    with pytest.raises(tier_c_campaign.TokenizerUnavailableError):
        tier_c_campaign.count_prompt_tokens("synthetic prompt")


def test_tokenizer_identity_is_stable_and_token_boundary_deterministic() -> None:
    identity = tier_c_campaign.get_qwen_tokenizer_identity()
    assert len(identity) == 64
    assert identity == tier_c_campaign.get_qwen_tokenizer_identity()
    assert tier_c_campaign.count_prompt_tokens("A synthetic prompt.") == tier_c_campaign.count_prompt_tokens("A synthetic prompt.")
