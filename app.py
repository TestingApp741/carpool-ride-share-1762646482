import argparse
import json
import logging
import os
import random
import socket
from pathlib import Path
from typing import Optional

from flask import Flask, jsonify, send_from_directory, request

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

app = Flask(__name__)
app.config["JSONIFY_PRETTYPRINT_REGULAR"] = True


@app.route("/", methods=["GET"])
def serve_smoke_test():
    """
    Serve the smoke-test HTML page to verify UI rendering without static folder dependencies.
    """
    base_dir = Path(__file__).resolve().parent
    filename = "test_index.html"
    file_path = base_dir / filename
    if not file_path.is_file():
        app.logger.error(f"Smoke test file not found: {file_path}")
        return (
            "Smoke test HTML file not found on server. Please ensure test_index.html is present.",
            500,
        )
    return send_from_directory(base_dir, filename)


@app.route("/api/health", methods=["GET"])
def health_check():
    """
    Health check endpoint for automated monitoring.
    Returns JSON with status 'ok'.
    """
    response = {"status": "ok"}
    return jsonify(response), 200


def _find_free_port() -> int:
    """
    Find a free port on localhost by binding to port 0.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("", 0))
        return s.getsockname()[1]


def _parse_cli_args() -> argparse.Namespace:
    """
    Parse command line arguments for host and port.
    """
    parser = argparse.ArgumentParser(description="Run the Carpool Flask server.")
    parser.add_argument(
        "--host",
        type=str,
        default="0.0.0.0",
        help="Host IP to listen on (default: 0.0.0.0)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Port number to listen on (default: env PREVIEW_SERVER_PORT or PORT or random free port)",
    )
    return parser.parse_args()


def _determine_port(cli_port: Optional[int]) -> int:
    """
    Determine the port to run the server on, prioritizing CLI arg, then env vars, then random free port.
    """
    if cli_port is not None:
        return cli_port

    for env_var in ("PREVIEW_SERVER_PORT", "PORT"):
        port_str = os.getenv(env_var)
        if port_str:
            try:
                port = int(port_str)
                if 1 <= port <= 65535:
                    return port
                else:
                    app.logger.warning(
                        f"Environment variable {env_var}={port} is out of valid port range."
                    )
            except ValueError:
                app.logger.warning(
                    f"Environment variable {env_var}={port_str} is not a valid integer."
                )
    return _find_free_port()


def _configure_logging():
    """
    Configure logging for the Flask app.
    """
    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] %(levelname)s in %(module)s: %(message)s",
    )
    app.logger.setLevel(logging.INFO)


if __name__ == "__main__":
    _configure_logging()
    args = _parse_cli_args()
    host = args.host
    port = _determine_port(args.port)
    app.logger.info(f"Starting server on {host}:{port}")
    # Critical: debug=False to avoid multiprocessing semaphore leaks
    app.run(host=host, port=port, debug=False)