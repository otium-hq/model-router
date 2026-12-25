import logging

import uvicorn

from src import config
from src.app import connect, create_app, load_detectors


def main() -> None:
    """Load the config and the name model, then serve."""
    cfg = config.load_config()
    config.setup_logger(cfg)
    logging.info(f"Running with: Config( {cfg} )")
    app = create_app(
        connect(cfg), cfg.provider_model, *load_detectors(cfg), in_home=cfg.in_home
    )
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level=cfg.log_level.lower())


if __name__ == "__main__":
    main()
