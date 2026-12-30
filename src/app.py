import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Optional

import httpx
from fastapi import FastAPI

from src.chat.chat_controller import ChatController
from src.config import Config
from src.redaction.conceal import Detector
from src.redaction.family import family_finder, read_family
from src.redaction.people import PeopleFinder
from src.redaction.public import read_lines, without_public
from src.redaction.rules import find
from src.redaction.shorten import Shortener


def load_detectors(config: Config) -> tuple[list[Detector], Shortener]:
    """Rules for everything with a format, the model for names and addresses."""
    # Reason: first, because a value keeps the kind it was found as first
    family = [] if config.in_home else [family_finder(read_family(config.family_names))]
    people = PeopleFinder.load(config.people_model, config.people_model_threads)
    ours = read_lines(config.public_prompts)
    detectors = [
        without_public(detect, ours) for detect in (*family, find, people.find)
    ]
    return detectors, Shortener(people.tokenize, detectors, config.max_message_tokens)


def connect(config: Config) -> Optional[httpx.Client]:
    """Open the connection to the provider, or None while the home has no key file."""
    if not Path(config.provider_key_file).exists():
        logging.warning("no provider key yet, every chat will be refused")
        return None
    key = Path(config.provider_key_file).read_text().strip()
    return httpx.Client(
        base_url=config.provider_url,
        headers={"Authorization": f"Bearer {key}"} if key else {},
        # Reason: a long answer may take minutes to start
        timeout=httpx.Timeout(config.provider_timeout_s, connect=10),
    )


def create_app(
    provider: Optional[httpx.Client],
    model: str,
    detectors: Sequence[Detector],
    shorten: Shortener,
    in_home: bool = False,
) -> FastAPI:
    """Put the server together."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(
        ChatController(provider, model, detectors, shorten, in_home).router
    )
    return app
