"""add home location to users

Revision ID: f3c8d1a4e9b2
Revises: a1f4b89c3d72
Create Date: 2026-05-12 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'f3c8d1a4e9b2'
down_revision: Union[str, None] = 'a1f4b89c3d72'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('home_lat', sa.Double(), nullable=True))
    op.add_column('users', sa.Column('home_lng', sa.Double(), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'home_lng')
    op.drop_column('users', 'home_lat')
