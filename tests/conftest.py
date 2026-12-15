import functools
import http.server
import os
import threading
from pathlib import Path

import pytest

DEMO_SITE = Path(__file__).resolve().parents[1] / "examples" / "demo-site"


@pytest.fixture(scope="session")
def demo_site_url():
    """Serve examples/demo-site on a free local port for the crawl tests."""
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DEMO_SITE))
    handler.log_message = lambda *a, **k: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/index.html"
    server.shutdown()


@pytest.fixture(scope="session")
def browser_channel():
    """Set DOCSHOT_TEST_CHANNEL=chrome to test with an installed Chrome."""
    return os.environ.get("DOCSHOT_TEST_CHANNEL") or None
