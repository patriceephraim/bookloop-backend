"""add embedding column to books

Revision ID: e2a5cd31d482
Revises: 562c451e7508
Create Date: 2026-05-10 15:43:58.397029

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import pgvector.sqlalchemy


# revision identifiers, used by Alembic.
revision: str = 'e2a5cd31d482'
down_revision: Union[str, None] = '562c451e7508'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('books', sa.Column('embedding', pgvector.sqlalchemy.vector.VECTOR(dim=1024), nullable=True))


def downgrade() -> None:
    op.drop_column('books', 'embedding')