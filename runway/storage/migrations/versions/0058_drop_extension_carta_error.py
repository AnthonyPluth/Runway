"""The browser extension's last Carta error goes. A read of Carta's pages that found no grants saves a sentence in
settings (carta_web_last_error), and only a later read that found grants clears it. The extension's ended "Download
what it read (Settings -> Connections -> Browser extension -> Carta) so the reading can be fixed.", and since the
extension went (0053 removed its other leftovers) Settings and Equity show it as Runway for iPhone's failure, naming a
place in Settings that's gone, until a read from the app finds grants, which may be never. So the sentence goes when it
names the extension's place; one Runway for iPhone's own read saved (it names Store imports) is real and stays. Nothing
else changes: when Carta was last read, what read it and what was read so far (carta_web_last, carta_web_last_via and
carta_web_capture) stay as they are. A backup from before this is brought up to date the same way when it's restored.

Going back down changes nothing: the sentence doesn't come back.

Revision ID: 0058
Revises: 0057
"""
import sqlalchemy as sa
from alembic import op

revision = '0058'
down_revision = '0057'
branch_labels = None
depends_on = None

KEY = 'carta_web_last_error'
EXTENSIONS = 'Browser extension'   # the place in Settings only the extension's sentence named


def upgrade() -> None:
    bind = op.get_bind()
    value = bind.execute(sa.text("SELECT value FROM settings WHERE key = :key"), {'key': KEY}).scalar()
    # Compared here rather than with LIKE, which ignores case on SQLite and not on Postgres.
    if value is not None and EXTENSIONS in value:
        bind.execute(sa.text("DELETE FROM settings WHERE key = :key"), {'key': KEY})


def downgrade() -> None:
    pass
