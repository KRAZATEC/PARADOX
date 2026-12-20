import secrets

import uvicorn

from controller.api import create_app

if __name__ == "__main__":
    token = secrets.token_urlsafe(32)
    print(f"Private control center URL   http://127.0.0.1:8765/#{token}", flush=True)
    uvicorn.run(create_app(token), host="127.0.0.1", port=8765, access_log=False)
