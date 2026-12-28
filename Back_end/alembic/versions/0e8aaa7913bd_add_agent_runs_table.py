"""add_agent_runs_table

Revision ID: 0e8aaa7913bd
Revises: 779966ca25c2
Create Date: 2026-12-28 14:19:40.886876

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


# revision identifiers, used by Alembic.
revision: str = '0e8aaa7913bd'
down_revision: Union[str, Sequence[str], None] = '779966ca25c2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    # 1. 先给 ticket_messages 添加组合唯一约束
    op.create_unique_constraint(
        'uq_ticket_message_workspace_ticket_id',
        'ticket_messages',
        ['workspace_id', 'ticket_id', 'id']
    )

    # 2. 创建 agent_runs 表
    op.create_table(
        'agent_runs',

        sa.Column(
            'id',
            sa.BigInteger(),
            autoincrement=True,
            nullable=False,
            comment='Agent 任务 ID'
        ),

        sa.Column(
            'workspace_id',
            sa.BigInteger(),
            nullable=False,
            comment='所属企业 ID'
        ),

        sa.Column(
            'ticket_id',
            sa.BigInteger(),
            nullable=False,
            comment='所属工单 ID'
        ),

        sa.Column(
            'trigger_message_id',
            sa.BigInteger(),
            nullable=False,
            comment='触发当前任务的原始消息 ID'
        ),

        sa.Column(
            'route',
            sa.String(length=24),
            nullable=True,
            comment='任务路由：KNOWLEDGE、BUSINESS、DIAGNOSIS、HIGH_RISK'
        ),

        sa.Column(
            'status',
            sa.String(length=24),
            server_default='RUNNING',
            nullable=False,
            comment='Agent 任务执行状态'
        ),

        sa.Column(
            'current_node',
            sa.String(length=64),
            nullable=True,
            comment='当前或最后执行的 LangGraph 节点'
        ),

        sa.Column(
            'pending_event_id',
            sa.String(length=128),
            nullable=True,
            comment='等待中的客户补充或人工审核事件 ID'
        ),

        sa.Column(
            'analysis',
            sa.JSON(),
            nullable=True,
            comment='任务摘要、分类、优先级、风险标记及缺失字段'
        ),

        sa.Column(
            'evidence',
            sa.JSON(),
            nullable=True,
            comment='知识库引用、检索排名及业务查询的脱敏摘要'
        ),

        sa.Column(
            'trace',
            sa.JSON(),
            nullable=True,
            comment='执行节点、工具调用、耗时、重试及升级原因'
        ),

        sa.Column(
            'model_config',
            sa.JSON(),
            nullable=False,
            comment='模型、Prompt、向量索引及配置版本'
        ),

        sa.Column(
            'input_tokens',
            mysql.INTEGER(unsigned=True),
            nullable=True,
            comment='输入 Token 数量'
        ),

        sa.Column(
            'output_tokens',
            mysql.INTEGER(unsigned=True),
            nullable=True,
            comment='输出 Token 数量'
        ),

        sa.Column(
            'active_ms',
            mysql.BIGINT(unsigned=True),
            server_default='0',
            nullable=False,
            comment='累计实际运行耗时，单位毫秒，不包含人工等待时间'
        ),

        sa.Column(
            'started_at',
            mysql.DATETIME(fsp=3),
            server_default=sa.text('CURRENT_TIMESTAMP(3)'),
            nullable=False,
            comment='任务启动时间'
        ),

        sa.Column(
            'finished_at',
            mysql.DATETIME(fsp=3),
            nullable=True,
            comment='任务结束时间'
        ),

        sa.Column(
            'create_time',
            sa.DateTime(),
            server_default=sa.text('now()'),
            nullable=False,
            comment='创建时间'
        ),

        sa.Column(
            'update_time',
            sa.DateTime(),
            server_default=sa.text('now()'),
            nullable=False,
            comment='修改时间'
        ),

        # 外键约束
        sa.ForeignKeyConstraint(
            ['ticket_id'],
            ['tickets.id']
        ),

        sa.ForeignKeyConstraint(
            ['workspace_id'],
            ['workspaces.id']
        ),

        # 组合外键约束
        sa.ForeignKeyConstraint(
            ['workspace_id', 'ticket_id', 'trigger_message_id'],
            [
                'ticket_messages.workspace_id',
                'ticket_messages.ticket_id',
                'ticket_messages.id'
            ],
            name='fk_agent_run_trigger_message'
        ),

        # 主键
        sa.PrimaryKeyConstraint('id'),

        # 组合唯一约束
        sa.UniqueConstraint(
            'workspace_id',
            'ticket_id',
            'id',
            name='uq_agent_run_workspace_ticket_id'
        ),

        # 消息幂等约束
        sa.UniqueConstraint(
            'workspace_id',
            'ticket_id',
            'trigger_message_id',
            name='uq_agent_run_trigger_message'
        )
    )

    # 3. 创建索引
    op.create_index(
        'ix_agent_run_workspace_status_started',
        'agent_runs',
        ['workspace_id', 'status', 'started_at'],
        unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""

    # 1. 删除 agent_runs 索引
    op.drop_index(
        'ix_agent_run_workspace_status_started',
        table_name='agent_runs'
    )

    # 2. 删除 agent_runs 表，同时移除其外键
    op.drop_table('agent_runs')

    # 3. 删除 ticket_messages 上新增的组合唯一约束
    op.drop_constraint(
        'uq_ticket_message_workspace_ticket_id',
        'ticket_messages',
        type_='unique'
    )