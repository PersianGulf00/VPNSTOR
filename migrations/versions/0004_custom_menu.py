"""Configurable Telegram main menu labels, layout, styles and custom emoji icons."""
from alembic import op
import sqlalchemy as sa
revision="0004_custom_menu"
down_revision="0003_costs"
branch_labels=None
depends_on=None
BUTTONS=[
 ("shop","فروشگاه خدمات دیجیتال","primary",0,True),
 ("premium","تلگرام پریمیوم","danger",1,False),
 ("stars","تلگرام استارز","danger",2,False),
 ("ton","خرید و فروش TON","success",3,False),
 ("gifts","خرید گیفت تلگرام","success",4,False),
 ("nft","NFT و Collectible Gifts","primary",5,False),
 ("account","خدمات اکانت تلگرام","primary",6,False),
 ("star_services","مدیریت استارز","success",7,False),
 ("wallet","کیف پول","primary",8,False),
 ("deposit","افزایش موجودی","success",9,False),
 ("withdraw","برداشت","danger",10,False),
 ("transactions","سوابق تراکنش‌ها","primary",11,False),
 ("orders","سفارش‌های من","primary",12,False),
 ("support","پشتیبانی و ثبت تیکت","danger",13,False),
 ("referral","دعوت دوستان","success",14,False),
 ("help","قوانین و راهنما","primary",15,True),
]
def upgrade():
    bind=op.get_bind();inspector=sa.inspect(bind)
    if "menu_buttons" not in inspector.get_table_names():
        op.create_table("menu_buttons",
          sa.Column("id",sa.Integer(),primary_key=True),
          sa.Column("key",sa.String(64),nullable=False,unique=True),
          sa.Column("label",sa.String(80),nullable=False),
          sa.Column("style",sa.String(12),nullable=False,server_default="primary"),
          sa.Column("icon_custom_emoji_id",sa.String(64),nullable=True),
          sa.Column("sort_order",sa.Integer(),nullable=False,server_default="0"),
          sa.Column("active",sa.Boolean(),nullable=False,server_default=sa.true()),
          sa.Column("wide",sa.Boolean(),nullable=False,server_default=sa.false()))
        op.create_index("ix_menu_buttons_key","menu_buttons",["key"],unique=True)
    table=sa.table("menu_buttons",sa.column("key",sa.String),sa.column("label",sa.String),sa.column("style",sa.String),sa.column("sort_order",sa.Integer),sa.column("active",sa.Boolean),sa.column("wide",sa.Boolean))
    for key,label,style,order,wide in BUTTONS:
        exists=bind.execute(sa.select(table.c.key).where(table.c.key==key)).first()
        if not exists: bind.execute(table.insert().values(key=key,label=label,style=style,sort_order=order,active=True,wide=wide))
def downgrade():
    op.drop_index("ix_menu_buttons_key",table_name="menu_buttons");op.drop_table("menu_buttons")
