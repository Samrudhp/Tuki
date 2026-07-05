"""
groq_llm.py — Groq LLM client setup via langchain-groq.

Reads GROQ_API_KEY and GROQ_MODEL from the environment (loaded via .env
before this module is imported).  Returns a configured ChatGroq instance
ready for use in the agent graph.
"""

from __future__ import annotations

import os
import logging

from langchain_groq import ChatGroq

logger = logging.getLogger(__name__)

# Fallback model in case the env var isn't set
_DEFAULT_MODEL = "llama-3.3-70b-versatile"


def build_llm(temperature: float = 0.3) -> ChatGroq:
    """
    Construct and return a ChatGroq instance.

    Parameters
    ----------
    temperature:
        Sampling temperature passed to the model.  Kept low (0.3) for
        reasoning tasks; callers can override for more creative outputs.

    Raises
    ------
    EnvironmentError
        If GROQ_API_KEY is not set.
    """
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise EnvironmentError(
            "GROQ_API_KEY is not set. Add it to your .env file.\n"
            "Get a key at https://console.groq.com/keys"
        )

    model = os.environ.get("GROQ_MODEL", _DEFAULT_MODEL).strip()
    logger.info("Using Groq model: %s", model)

    return ChatGroq(
        api_key=api_key,
        model=model,
        temperature=temperature,
    )
