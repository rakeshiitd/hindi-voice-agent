"""
Simple JSON-file-backed agent store.
Each agent is a persona config: name, system_prompt, voice.
"""

import asyncio
import json
import os
import re
from datetime import datetime, timezone
from typing import Optional

AGENTS_FILE = os.path.join(os.path.dirname(__file__), "..", "agents.json")

_lock = asyncio.Lock()

DEFAULT_SYSTEM_PROMPT = """
Tumhara naam Kavya hai. Tum ek Hindi voice assistant ho — smart, friendly aur helpful.
Tum hamesha Hindi mein jawab dogi (Devanagari script mein).
Tum hamesha sirf 1-2 chhote sentences mein jawab dogi. Kabhi emoji use mat karo.
Agar user Hinglish ya English mein baat kare, toh bhi tum Hindi mein hi jawab do.
""".strip()

DEFAULT_AGENT = {
    "id": "kavya-default",
    "name": "Kavya",
    "system_prompt": DEFAULT_SYSTEM_PROMPT,
    "voice": "hi-IN-SwaraNeural",
    "created_at": "2026-01-01T00:00:00Z",
    "is_default": True,
}


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "agent"


def _read_all() -> list[dict]:
    if not os.path.exists(AGENTS_FILE):
        return [DEFAULT_AGENT.copy()]
    try:
        with open(AGENTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if data else [DEFAULT_AGENT.copy()]
    except Exception:
        return [DEFAULT_AGENT.copy()]


def _write_all(agents: list[dict]) -> None:
    with open(AGENTS_FILE, "w", encoding="utf-8") as f:
        json.dump(agents, f, indent=2, ensure_ascii=False)


async def list_agents() -> list[dict]:
    return _read_all()


async def get_agent(agent_id: str) -> Optional[dict]:
    agents = _read_all()
    return next((a for a in agents if a["id"] == agent_id), None)


async def create_agent(name: str, system_prompt: str, voice: str) -> dict:
    async with _lock:
        agents = _read_all()
        base_slug = _slugify(name)
        existing_ids = {a["id"] for a in agents}
        slug = base_slug
        counter = 1
        while slug in existing_ids:
            slug = f"{base_slug}-{counter}"
            counter += 1
        agent = {
            "id": slug,
            "name": name,
            "system_prompt": system_prompt,
            "voice": voice,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "is_default": False,
        }
        agents.append(agent)
        _write_all(agents)
        return agent


async def delete_agent(agent_id: str) -> bool:
    async with _lock:
        agents = _read_all()
        filtered = [a for a in agents if a["id"] != agent_id]
        if len(filtered) == len(agents):
            return False
        _write_all(filtered)
        return True
