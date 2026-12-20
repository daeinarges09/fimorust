Filmju Python / Render
======================
Build: pip install -r requirements.txt
Start: uvicorn app:app --host 0.0.0.0 --port $PORT

Render Environment Variables:
APP_PASSWORD       Required private password for this web app
SESSION_SECRET     Long random secret; keep stable between deploys
FILMJU_MOBILE      Filmju account mobile
FILMJU_PASSWORD    Filmju account password
FILMJU_CAPTCHA_RESPONSE  Optional; leave empty to require manual captcha

Persistent disk is mounted at /var/data by render.yaml.
Never commit real credentials. Rotate credentials if they were shared in source.
