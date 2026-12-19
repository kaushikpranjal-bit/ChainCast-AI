"""Accounts, workspaces and per-business data isolation.

Adds users, businesses, memberships, invitations, sessions and password resets,
and a ``business_id`` on every data table. Any rows that already exist (from a
v1.0 single-business install) are moved into one workspace named
"Imported workspace"; an owner can be attached with ``python -m app.manage``.
SKUs and supplier names become unique per business instead of globally.

Revision ID: 0002
Revises: 0001
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Lets batch mode address the unnamed constraints created by v1.0.
CONVENTION = {
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
}
TENANT_TABLES = ("suppliers", "products", "sales", "purchase_orders", "stock_adjustments")
ROLE = sa.Enum("owner", "manager", "staff", name="role", native_enum=False)


def upgrade() -> None:
    op.create_table(
        "businesses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("industry", sa.String(60), nullable=False),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("last_login_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_table(
        "memberships",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("business_id", sa.Integer(), nullable=False),
        sa.Column("role", ROLE, nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE",
                                name="fk_memberships_user_id_users"),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE",
                                name="fk_memberships_business_id_businesses"),
        sa.UniqueConstraint("user_id", "business_id", name="uq_memberships_user_id_business_id"),
    )
    op.create_index("ix_memberships_business_id", "memberships", ["business_id"])
    op.create_table(
        "invitations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("role", ROLE, nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("invited_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("accepted_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE",
                                name="fk_invitations_business_id_businesses"),
        sa.ForeignKeyConstraint(["invited_by_id"], ["users.id"], ondelete="SET NULL",
                                name="fk_invitations_invited_by_id_users"),
        sa.UniqueConstraint("token_hash", name="uq_invitations_token_hash"),
    )
    op.create_index("ix_invitations_business_id", "invitations", ["business_id"])
    op.create_table(
        "auth_sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("business_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE",
                                name="fk_auth_sessions_user_id_users"),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="SET NULL",
                                name="fk_auth_sessions_business_id_businesses"),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_table(
        "password_resets",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE",
                                name="fk_password_resets_user_id_users"),
    )
    op.create_index("ix_password_resets_user_id", "password_resets", ["user_id"])

    # Existing single-business data moves into one workspace.
    conn = op.get_bind()
    has_rows = any(conn.execute(sa.text(f"SELECT 1 FROM {t} LIMIT 1")).first() for t in TENANT_TABLES)
    imported_id = None
    if has_rows:
        conn.execute(sa.text(
            "INSERT INTO businesses (name, industry, country, currency, is_demo) "
            "VALUES ('Imported workspace', 'Other', 'US', 'USD', 0)"
        ))
        imported_id = conn.execute(sa.text("SELECT max(id) FROM businesses")).scalar_one()

    for table in TENANT_TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("business_id", sa.Integer(), nullable=True))
        if imported_id is not None:
            conn.execute(sa.text(f"UPDATE {table} SET business_id = :b"), {"b": imported_id})
        with op.batch_alter_table(table, naming_convention=CONVENTION) as batch:
            batch.alter_column("business_id", existing_type=sa.Integer(), nullable=False)
            batch.create_foreign_key(f"fk_{table}_business_id_businesses", "businesses",
                                     ["business_id"], ["id"], ondelete="CASCADE")
            batch.create_index(f"ix_{table}_business_id", ["business_id"])
            if table == "suppliers":
                batch.drop_constraint("uq_suppliers_name", type_="unique")
                batch.create_unique_constraint("uq_suppliers_business_id_name", ["business_id", "name"])
            if table == "products":
                batch.drop_constraint("uq_products_sku", type_="unique")
                batch.create_unique_constraint("uq_products_business_id_sku", ["business_id", "sku"])
            if table == "sales":
                batch.drop_index("ix_sales_date")
                batch.create_index("ix_sales_business_date", ["business_id", "sale_date"])


def downgrade() -> None:
    conn = op.get_bind()
    if conn.execute(sa.text("SELECT count(*) FROM businesses")).scalar_one() > 1:
        raise RuntimeError("Cannot downgrade: more than one business exists and v1.0 holds only one.")
    for table in reversed(TENANT_TABLES):
        with op.batch_alter_table(table, naming_convention=CONVENTION) as batch:
            if table == "sales":
                batch.drop_index("ix_sales_business_date")
                batch.create_index("ix_sales_date", ["sale_date"])
            if table == "products":
                batch.drop_constraint("uq_products_business_id_sku", type_="unique")
                batch.create_unique_constraint("uq_products_sku", ["sku"])
            if table == "suppliers":
                batch.drop_constraint("uq_suppliers_business_id_name", type_="unique")
                batch.create_unique_constraint("uq_suppliers_name", ["name"])
            batch.drop_index(f"ix_{table}_business_id")
            batch.drop_constraint(f"fk_{table}_business_id_businesses", type_="foreignkey")
            batch.drop_column("business_id")
    for table in ("password_resets", "auth_sessions", "invitations", "memberships", "users", "businesses"):
        op.drop_table(table)
