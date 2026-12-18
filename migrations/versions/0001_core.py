"""Initial core schema and default catalog groups."""
from alembic import op
from app.db.models import Base, Category
revision="0001_core"
down_revision=None
branch_labels=None
depends_on=None
def upgrade():
    bind=op.get_bind()
    Base.metadata.create_all(bind=bind)
    for i,(key,title) in enumerate([
        ("premium","تلگرام پریمیوم"),("stars","تلگرام استارز"),("ton","خرید و فروش TON"),
        ("gifts","گیفت تلگرام"),("nft","NFT و Collectible Gifts"),("digital","سایر خدمات دیجیتال")]):
        exists=bind.execute(Category.__table__.select().where(Category.key==key)).first()
        if not exists: bind.execute(Category.__table__.insert().values(key=key,title=title,sort_order=i,active=True))
def downgrade():
    Base.metadata.drop_all(bind=op.get_bind())
