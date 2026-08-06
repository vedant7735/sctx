# tui/config.py

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

CONFIG_DIR = Path.home() / ".sctx"
ENV_FILE = Path(".env")

VERSION = "0.4.0"

# Provider-to-model defaults for session start
DEFAULT_PROVIDER_MODELS = {
    "gemini": "gemini-3.1-flash-lite",
    "claude": "claude-3-5-sonnet-latest",
    "openai": "gpt-4o",
    "kimi": "moonshot-v1-8k",
}

# Full list of selectable models per provider
PROVIDER_MODELS = {
    "gemini": [
        ("gemini-3.1-flash-lite", "gemini-3.1-flash-lite"),
        ("gemini-2.5-pro", "gemini-2.5-pro"),
        ("gemini-2.5-flash", "gemini-2.5-flash"),
        ("gemini-2.5-flash-lite", "gemini-2.5-flash-lite"),
        ("gemini-1.5-pro", "gemini-1.5-pro"),
        ("gemini-1.5-flash", "gemini-1.5-flash")
    ],
    "claude": [
        ("claude-3-5-sonnet-latest", "claude-3-5-sonnet-latest"),
        ("claude-3-5-haiku-latest", "claude-3-5-haiku-latest"),
        ("claude-3-opus-latest", "claude-3-opus-latest")
    ],
    "openai": [
        ("gpt-4o", "gpt-4o"),
        ("gpt-4o-mini", "gpt-4o-mini"),
        ("o1-mini", "o1-mini"),
        ("o1-preview", "o1-preview")
    ],
    "kimi": [
        ("moonshot-v1-8k", "moonshot-v1-8k"),
        ("moonshot-v1-32k", "moonshot-v1-32k"),
        ("moonshot-v1-128k", "moonshot-v1-128k")
    ],
}



def get_saved_model() -> str | None:
    """
    Check .env or environment for the saved model configuration.
    """
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=True)
    return os.getenv("SCTX_MODEL")


def save_model(model: str) -> None:
    """
    Write model configuration to .env file for future sessions.
    """
    # Read existing lines
    existing_lines = []
    if ENV_FILE.exists():
        with open(ENV_FILE, "r") as f:
            existing_lines = f.readlines()

    # Remove existing SCTX_MODEL entry if present
    filtered = [
        line for line in existing_lines
        if not line.strip().startswith("SCTX_MODEL=")
    ]

    # Append new SCTX_MODEL entry
    filtered.append(f"SCTX_MODEL={model}\n")

    with open(ENV_FILE, "w") as f:
        f.writelines(filtered)

    # Reload env
    load_dotenv(ENV_FILE, override=True)


def get_saved_key(model: str) -> str | None:
    """
    Check .env for a saved API key for the given model.

    Returns the key string if found, None otherwise.
    """
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=True)
    env_var = _model_to_env_var(model)
    return os.getenv(env_var)


def save_key(model: str, api_key: str) -> None:
    """
    Write API key to .env file for future sessions.
    Creates .env if it does not exist.
    """
    env_var = _model_to_env_var(model)

    # Read existing lines
    existing_lines = []
    if ENV_FILE.exists():
        with open(ENV_FILE, "r") as f:
            existing_lines = f.readlines()

    # Remove existing entry for this model if present
    filtered = [
        line for line in existing_lines
        if not line.startswith(f"{env_var}=")
    ]

    # Append new entry
    filtered.append(f"{env_var}={api_key}\n")

    with open(ENV_FILE, "w") as f:
        f.writelines(filtered)

    # Reload env
    load_dotenv(override=True)


def _model_to_env_var(model: str) -> str:
    """
    Map model name to environment variable name.

    gemini → GEMINI_API_KEY
    claude → CLAUDE_API_KEY
    openai → OPENAI_API_KEY
    kimi   → KIMI_API_KEY
    """
    return f"{model.upper()}_API_KEY"


def get_saved_agent() -> str | None:
    """
    Check .env or environment for the saved agent configuration.
    """
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=True)
    return os.getenv("SCTX_AGENT_ID")


def save_agent(agent_id: str) -> None:
    """
    Write agent configuration to .env file for future sessions.
    """
    # Read existing lines
    existing_lines = []
    if ENV_FILE.exists():
        with open(ENV_FILE, "r") as f:
            existing_lines = f.readlines()

    # Remove existing SCTX_AGENT_ID entry if present
    filtered = [
        line for line in existing_lines
        if not line.strip().startswith("SCTX_AGENT_ID=")
    ]

    # Append new SCTX_AGENT_ID entry
    filtered.append(f"SCTX_AGENT_ID={agent_id}\n")

    with open(ENV_FILE, "w") as f:
        f.writelines(filtered)

    # Reload env
    load_dotenv(ENV_FILE, override=True)


def get_supported_models() -> list[str]:
    """
    Get the list of supported models/providers.
    """
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=True)
    val = os.getenv("SCTX_PROVIDERS")
    if val:
        return [x.strip() for x in val.split(",") if x.strip()]
    return ["gemini", "claude", "openai", "kimi"]


def save_supported_models(models: list[str]) -> None:
    """
    Save the list of supported models/providers to configuration.
    """
    val = ",".join(models)
    
    # Read existing lines
    existing_lines = []
    if ENV_FILE.exists():
        with open(ENV_FILE, "r") as f:
            existing_lines = f.readlines()
            
    filtered = [
        line for line in existing_lines
        if not line.strip().startswith("SCTX_PROVIDERS=")
    ]
    filtered.append(f"SCTX_PROVIDERS={val}\n")
    
    with open(ENV_FILE, "w") as f:
        f.writelines(filtered)
        
    load_dotenv(ENV_FILE, override=True)
    
    # Mutate SUPPORTED_MODELS in-place
    SUPPORTED_MODELS.clear()
    SUPPORTED_MODELS.extend(get_supported_models())


# Initialize supported models list
SUPPORTED_MODELS = []
SUPPORTED_MODELS.extend(get_supported_models())

