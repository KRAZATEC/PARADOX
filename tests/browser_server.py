"""Serve the built application on a private test port."""

import os

import uvicorn

from controller.api import create_app

if __name__ == "__main__":
    uvicorn.run(
        create_app(os.environ["PARADOX_TEST_TOKEN"]),
        host="127.0.0.1",
        port=8876,
        access_log=False,
    )
