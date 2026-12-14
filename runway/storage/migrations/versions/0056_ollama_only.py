"""The AI runs only on your own Ollama server: OpenRouter is gone. Its settings go: the API key (openrouter_api_key,
encrypted), the provider choice (ai_provider: unset for OpenRouter, "ollama"), OpenRouter's model ids (llm_model,
card_ai_model) and whether Churning's card lookups searched the web (churn_ai_web, OpenRouter's search). The Ollama
server's address and model (ollama_url, ollama_model) stay as they were: the AI is set up wherever an address is saved,
whatever the provider said. An instance that used OpenRouter has the AI off until an Ollama address is entered; new
merchants wait in To review, as they do with no AI set up. A backup from before this is brought up to date the same way
when it's restored.

Going back down changes nothing: the settings are gone, and the older version then has OpenRouter chosen with no key
(the AI off) until it's set up again.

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
    op.get_bind().execute(sa.text("DELETE FROM settings WHERE key IN :keys").bindparams(sa.bindparam('keys', expanding=True)),
                          {'keys': list(KEYS)})


def downgrade() -> None:
    pass
