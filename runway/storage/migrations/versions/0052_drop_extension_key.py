"""The browser extension is gone: Runway for iPhone does the store imports, with its own sign-in. What only the extension
used goes: its key (retail_token_hash, retail_token_created, retail_token_owner and retail_token_used, in settings), so
a key someone may still hold opens nothing even on a Runway taken back down, and the notifications log's "sign in to
the store" entries (notify_log keys extsignin:<store> and extsignin:<store>:resumed, each with the "@<person>:" prefix
of whoever was told, with sign-in). A person's saved choice for that notification ("ext_signin" in their
notification settings) is left: notify.prefs reads only the choices it knows, and the next save drops it. A backup
from before this is brought up to date the same way when it's restored.

The record of which imports Runway for iPhone did (retail_last_via_<store>, carta_web_last_via) stays as it is: an
import with nothing there was the extension's.

Going back down changes nothing: the key's hash is gone, and the older version then has no key until a new one is made.

Revision ID: 0052
Revises: 0051
"""
import sqlalchemy as sa
from alembic import op

revision = '0052'
down_revision = '0051'
branch_labels = None
depends_on = None

KEYS = ('retail_token_hash', 'retail_token_created', 'retail_token_owner', 'retail_token_used')


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM settings WHERE key IN :keys").bindparams(sa.bindparam('keys', expanding=True)),
                 {'keys': list(KEYS)})
    # Without sign-in the key is the notification's own; with it, "@", 16 hex digits of the person and ":" come first
    # (notify._log_key). Each "_" in LIKE is one character.
    bind.execute(sa.text("DELETE FROM notify_log WHERE key LIKE 'extsignin:%' OR key LIKE '@________________:extsignin:%'"))


def downgrade() -> None:
    pass
