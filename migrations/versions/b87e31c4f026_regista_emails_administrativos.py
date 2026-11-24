"""regista emails administrativos e tentativas de reenvio

Revision ID: b87e31c4f026
Revises: c43fd13b2c0b
Create Date: 2026-11-24
"""
from alembic import op
import sqlalchemy as sa


revision = 'b87e31c4f026'
down_revision = 'c43fd13b2c0b'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'admin_emails',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('destinatario_id', sa.Integer(), nullable=False),
        sa.Column('destinatario_username', sa.String(length=64), nullable=False),
        sa.Column('destinatario_email', sa.String(length=120), nullable=False),
        sa.Column('assunto', sa.String(length=250), nullable=False),
        sa.Column('corpo', sa.Text(), nullable=False),
        sa.Column('estado', sa.String(length=16), nullable=False),
        sa.Column('motivo', sa.String(length=500), nullable=True),
        sa.Column('message_id', sa.String(length=128), nullable=True),
        sa.Column('criado_por_id', sa.Integer(), nullable=False),
        sa.Column('criado_em', sa.DateTime(), nullable=False),
        sa.Column('chave_idempotencia', sa.String(length=64), nullable=False),
        sa.Column('reenvio_de_id', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['reenvio_de_id'], ['admin_emails.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('chave_idempotencia'),
    )
    op.create_index(
        op.f('ix_admin_emails_destinatario_id'), 'admin_emails',
        ['destinatario_id'], unique=False)
    op.create_index(
        op.f('ix_admin_emails_reenvio_de_id'), 'admin_emails',
        ['reenvio_de_id'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_admin_emails_reenvio_de_id'), table_name='admin_emails')
    op.drop_index(op.f('ix_admin_emails_destinatario_id'), table_name='admin_emails')
    op.drop_table('admin_emails')
