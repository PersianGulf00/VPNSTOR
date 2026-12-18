"""Snapshot product acquisition cost for margin reports."""
from alembic import op
import sqlalchemy as sa
revision="0003_costs"
down_revision="0002_referrals"
branch_labels=None
depends_on=None
def upgrade():
    bind=op.get_bind();tables=set(sa.inspect(bind).get_table_names())
    if "products" in tables and "cost_minor" not in {c["name"] for c in sa.inspect(bind).get_columns("products")}:
        op.add_column("products",sa.Column("cost_minor",sa.BigInteger(),nullable=True))
    if "orders" in tables and "cost_minor" not in {c["name"] for c in sa.inspect(bind).get_columns("orders")}:
        op.add_column("orders",sa.Column("cost_minor",sa.BigInteger(),nullable=True))
def downgrade():
    bind=op.get_bind()
    for table in ("orders","products"):
        if table in sa.inspect(bind).get_table_names() and "cost_minor" in {c["name"] for c in sa.inspect(bind).get_columns(table)}: op.drop_column(table,"cost_minor")
