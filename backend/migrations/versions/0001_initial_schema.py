"""initial schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-10
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JsonType = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=True),
        sa.Column("kyc_status", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kyc_status IN ('none','pending','verified','failed')",
            name="ck_users_kyc_status",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )

    op.create_table(
        "kyc_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("provider_ref", sa.String(length=100), nullable=True),
        sa.Column("id_type", sa.String(length=10), nullable=False),
        sa.Column("id_last4", sa.String(length=4), nullable=True),
        sa.Column("liveness_passed", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_kyc_records_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_kyc_records"),
    )

    op.create_table(
        "accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("type", sa.String(length=20), nullable=False),
        sa.Column("provider_ref", sa.String(length=100), nullable=True),
        sa.Column("account_number", sa.String(length=20), nullable=True),
        sa.Column("bank_name", sa.String(length=100), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "type IN ('collection','savings','external')",
            name="ck_accounts_type",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_accounts_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_accounts"),
        sa.UniqueConstraint("account_number", name="uq_accounts_account_number"),
        sa.UniqueConstraint("user_id", "type", name="uq_accounts_user_type"),
    )
    op.create_index(
        "uq_accounts_one_external",
        "accounts",
        ["type"],
        unique=True,
        postgresql_where=sa.text("type = 'external'"),
        sqlite_where=sa.text("type = 'external'"),
    )

    op.create_table(
        "payins",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("provider_reference", sa.String(length=150), nullable=False),
        sa.Column("amount_kobo", sa.BigInteger(), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("amount_kobo > 0", name="ck_payins_amount_positive"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], name="fk_payins_account_id_accounts"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_payins_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_payins"),
        sa.UniqueConstraint("provider_reference", name="uq_payins_provider_reference"),
    )

    op.create_table(
        "ledger_transactions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("reference", sa.String(length=150), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ledger_transactions"),
        sa.UniqueConstraint("reference", name="uq_ledger_transactions_reference"),
    )

    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("ledger_txn_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("amount_kobo", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("amount_kobo <> 0", name="ck_ledger_entries_amount_nonzero"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name="fk_ledger_entries_account_id_accounts"
        ),
        sa.ForeignKeyConstraint(
            ["ledger_txn_id"],
            ["ledger_transactions.id"],
            name="fk_ledger_entries_ledger_txn_id_ledger_transactions",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ledger_entries"),
    )

    op.create_table(
        "beneficiaries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("bank_code", sa.String(length=20), nullable=False),
        sa.Column("account_number", sa.String(length=20), nullable=False),
        sa.Column("account_name", sa.String(length=200), nullable=True),
        sa.Column("paystack_recipient_code", sa.String(length=100), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_beneficiaries_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_beneficiaries"),
    )

    op.create_table(
        "split_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("cycle_day", sa.Integer(), nullable=False),
        sa.CheckConstraint("cycle_day BETWEEN 1 AND 28", name="ck_split_rules_cycle_day"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_split_rules_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_split_rules"),
    )

    op.create_table(
        "split_rule_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("rule_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("destination", sa.String(length=20), nullable=False),
        sa.Column("beneficiary_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("amount_kobo", sa.BigInteger(), nullable=True),
        sa.Column("basis_points", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "(kind = 'fixed' AND amount_kobo > 0 AND basis_points IS NULL) OR "
            "(kind = 'percent' AND basis_points BETWEEN 1 AND 10000 AND amount_kobo IS NULL)",
            name="ck_split_rule_items_amount_matches_kind",
        ),
        sa.CheckConstraint(
            "(destination = 'beneficiary' AND beneficiary_id IS NOT NULL) OR "
            "(destination = 'savings')",
            name="ck_split_rule_items_destination_valid",
        ),
        sa.ForeignKeyConstraint(
            ["beneficiary_id"], ["beneficiaries.id"], name="fk_split_rule_items_beneficiary_id_beneficiaries"
        ),
        sa.ForeignKeyConstraint(["rule_id"], ["split_rules.id"], name="fk_split_rule_items_rule_id_split_rules"),
        sa.PrimaryKeyConstraint("id", name="pk_split_rule_items"),
        sa.UniqueConstraint("rule_id", "position", name="uq_split_rule_items_rule_position"),
    )

    op.create_table(
        "split_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("rule_id", sa.Uuid(), nullable=False),
        sa.Column("payin_id", sa.Uuid(), nullable=True),
        sa.Column("cycle_key", sa.String(length=20), nullable=False),
        sa.Column("trigger", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("input_kobo", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["payin_id"], ["payins.id"], name="fk_split_runs_payin_id_payins"),
        sa.ForeignKeyConstraint(["rule_id"], ["split_rules.id"], name="fk_split_runs_rule_id_split_rules"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_split_runs_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_split_runs"),
        sa.UniqueConstraint("user_id", "cycle_key", name="uq_split_runs_user_cycle"),
    )

    op.create_table(
        "transfers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("split_run_id", sa.Uuid(), nullable=False),
        sa.Column("rule_item_id", sa.Uuid(), nullable=False),
        sa.Column("beneficiary_id", sa.Uuid(), nullable=True),
        sa.Column("amount_kobo", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("provider_transfer_code", sa.String(length=100), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("amount_kobo > 0", name="ck_transfers_amount_positive"),
        sa.ForeignKeyConstraint(["beneficiary_id"], ["beneficiaries.id"], name="fk_transfers_beneficiary_id_beneficiaries"),
        sa.ForeignKeyConstraint(["rule_item_id"], ["split_rule_items.id"], name="fk_transfers_rule_item_id_split_rule_items"),
        sa.ForeignKeyConstraint(["split_run_id"], ["split_runs.id"], name="fk_transfers_split_run_id_split_runs"),
        sa.PrimaryKeyConstraint("id", name="pk_transfers"),
        sa.UniqueConstraint("split_run_id", "rule_item_id", name="uq_transfers_run_item"),
    )

    op.create_table(
        "webhook_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=30), nullable=False),
        sa.Column("event_ref", sa.String(length=150), nullable=False),
        sa.Column("payload", JsonType, nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_webhook_events"),
        sa.UniqueConstraint("provider", "event_ref", name="uq_webhook_events_provider_event"),
    )

    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_notifications_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_notifications"),
    )


def downgrade() -> None:
    op.drop_table("notifications")
    op.drop_table("webhook_events")
    op.drop_table("transfers")
    op.drop_table("split_runs")
    op.drop_table("split_rule_items")
    op.drop_table("split_rules")
    op.drop_table("beneficiaries")
    op.drop_table("ledger_entries")
    op.drop_table("ledger_transactions")
    op.drop_table("payins")
    op.drop_index("uq_accounts_one_external", table_name="accounts")
    op.drop_table("accounts")
    op.drop_table("kyc_records")
    op.drop_table("users")
