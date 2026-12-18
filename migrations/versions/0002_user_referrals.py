"""Add referral identity columns to installations created by the original schema."""
import secrets
from alembic import op
import sqlalchemy as sa
revision="0002_referrals"
down_revision="0001_core"
branch_labels=None
depends_on=None
def upgrade():
    bind=op.get_bind(); inspector=sa.inspect(bind)
    if "users" not in inspector.get_table_names(): return
    cols={c["name"] for c in inspector.get_columns("users")}
    if "referral_code" not in cols:
        op.add_column("users",sa.Column("referral_code",sa.String(24),nullable=True))
        rows=bind.execute(sa.text("SELECT id FROM users WHERE referral_code IS NULL")).all()
        for row in rows: bind.execute(sa.text("UPDATE users SET referral_code=:code WHERE id=:id"),{"code":secrets.token_urlsafe(9),"id":row.id})
        op.create_index("ix_users_referral_code","users",["referral_code"],unique=True)
    cols={c["name"] for c in sa.inspect(bind).get_columns("users")}
    if "referrer_id" not in cols:
        if bind.dialect.name=="sqlite":
            with op.batch_alter_table("users",recreate="always") as batch:
                batch.add_column(sa.Column("referrer_id",sa.Integer(),sa.ForeignKey("users.id",name="fk_users_referrer_id_users"),nullable=True))
        else: op.add_column("users",sa.Column("referrer_id",sa.Integer(),sa.ForeignKey("users.id",name="fk_users_referrer_id_users"),nullable=True))
def downgrade():
    bind=op.get_bind();cols={c["name"] for c in sa.inspect(bind).get_columns("users")}
    if "referrer_id" in cols: op.drop_column("users","referrer_id")
    if "referral_code" in cols:
        op.drop_index("ix_users_referral_code",table_name="users");op.drop_column("users","referral_code")
