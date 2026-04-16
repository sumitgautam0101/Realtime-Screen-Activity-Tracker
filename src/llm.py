"""
LLM interface — unified call for local and cloud models via LiteLLM.
"""

from litellm import completion
from config import ACTIVE_PROVIDER, PROVIDERS, LLM_MAX_TOKENS, LLM_TEMPERATURE


def llm_call(prompt, system=None, max_tokens=None, temperature=None):
    """
    Send a prompt to whichever LLM provider is active.

    Returns the response text as a string, or None on failure.
    """
    provider = PROVIDERS[ACTIVE_PROVIDER]

    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    kwargs = {
        "model": provider["model"],
        "messages": messages,
        "max_tokens": max_tokens or LLM_MAX_TOKENS,
        "temperature": temperature or LLM_TEMPERATURE,
    }

    if provider["api_base"]:
        kwargs["api_base"] = provider["api_base"]
    if provider["api_key"]:
        kwargs["api_key"] = provider["api_key"]

    try:
        resp = completion(**kwargs)
        return resp.choices[0].message.content
    except Exception as e:
        print(f"  [LLM] error ({ACTIVE_PROVIDER}): {e}")
        return None
