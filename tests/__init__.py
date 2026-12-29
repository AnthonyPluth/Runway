import os

os.environ.setdefault("RUNWAY_SECRET_KEY", "test-only-key-0123456789abcdefghijklmnop")

from runway.storage import env_keys, settings_keys

# A service key set in this machine's environment would stand in for the one a test saves.
for _key in settings_keys.ENV_KEYS:
    os.environ.pop(env_keys.variable(_key), None)
