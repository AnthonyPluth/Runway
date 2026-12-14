"""The AI runs only on your own Ollama server: OpenRouter is gone. Its settings go: the API key (openrouter_api_key,
encrypted), the provider choice (ai_provider: unset for OpenRouter, "ollama"), OpenRouter's model ids (llm_model,
card_ai_model) and whether Churning's card lookups searched the web (churn_ai_web, OpenRouter's search). The Ollama
server's address and model (ollama_url, ollama_model) stay as they were only where Ollama was the chosen provider: before
this, an address saved while OpenRouter was chosen was never used (and its field was hidden), so it is deleted rather
than start receiving transaction data. An instance that used OpenRouter has the AI off until an Ollama address is
entered; new merchants wait in To review, as they do with no AI set up. A backup from before this is brought up to date
the same way when it's restored.

Going back down: where an Ollama address is saved, the provider goes back to "ollama", so an instance that was on Ollama
is as it was. The OpenRouter settings don't come back.

Revision ID: 0056
Revises: 0055
"""
import sqlalchemy as sa
from alembic import op

revision = '0056'
down_revision = '0055'
branch_labels = None
depends_on = None

KEYS = ('openrouter_api_key', 'ai_provider', 'llm_model', 'card_ai_model', 'churn_ai_web')


def upgrade() -> None:
    conn = op.get_bind()
    chosen = conn.execute(sa.text("SELECT value FROM settings WHERE key = 'ai_provider'")).scalar()
    if chosen != 'ollama':   # unset meant OpenRouter: its Ollama address, if any, was never in use
        conn.execute(sa.text("DELETE FROM settings WHERE key IN ('ollama_url', 'ollama_model')"))
    op.get_bind().execute(sa.text("DELETE FROM settings WHERE key IN :keys").bindparams(sa.bindparam('keys', expanding=True)),
                          {'keys': list(KEYS)})


def downgrade() -> None:
    conn = op.get_bind()
    if conn.execute(sa.text("SELECT 1 FROM settings WHERE key = 'ollama_url' AND value <> ''")).first():
        conn.execute(sa.text("DELETE FROM settings WHERE key = 'ai_provider'"))
        conn.execute(sa.text("INSERT INTO settings (key, value) VALUES ('ai_provider', 'ollama')"))
