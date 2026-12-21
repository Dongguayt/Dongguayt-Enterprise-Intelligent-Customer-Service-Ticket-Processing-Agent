# ServicePilot 数据库设计（MySQL 8）

**从一张工单开始。** 张三说“同步失败了”，系统分配工单 501。客户和客服围绕这个问题说了三句话，仍然只有一个待解决的问题。要查“现在谁在处理”，看工单表。要查“刚才说过什么”，看消息表。要查“谁把问题转给了技术支持”，看事件表。

这是可直接用于建模的设计稿，没有创建数据库。企业、账号、数据和示例编号均为虚构。业务规则以 [项目 PRD](./PRD.md) 和知识包中的产品手册、操作规范为依据。

## 1. 先看数据长什么样

### 1.1 一张工单只有一行

**tickets（工单基本信息）** 存放当前值。以下是坐席已确认分诊、正在处理时的快照。

| id | workspace_id | requester_id | subject | category | priority | status | department_id | assignee_id |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 501 | 1001 | 11 | 同步失败 | API_INTEGRATION | P3 | IN_PROGRESS | 32 | 12 |

**ticket_messages（工单消息）** 每发一条就增加一行。下表的 501 都指向上面同一张工单。

| id | ticket_id | 发送者 | 内容 | 谁能看 | 时间 |
| --- | --- | --- | --- | --- | --- |
| 701 | 501 | 张三，客户 | 我的同步任务失败了，只有我受影响。 | 客户与坐席 | 10:00 |
| 702 | 501 | 系统追问 | 方便提供 HTTP 状态码和错误码吗？请勿粘贴令牌。 | 客户与坐席 | 10:01 |
| 703 | 501 | 张三，客户 | HTTP 429，API-2003。降低频率后还是失败。 | 客户与坐席 | 10:03 |
| 704 | 501 | 李四，坐席 | 已接手，先核对请求时间。 | 仅授权坐席 | 10:06 |

**ticket_events（工单事件）** 记录发生了什么变化。10:04 客服确认分诊，NEW → TRIAGED。10:05 指派李四，TRIAGED → IN_PROGRESS。字段的最新值在工单表中，事件表保留每次变更的原因和操作者。

如果把每条话都放进工单表，会重复存四份标题、负责人和状态。改一次负责人就要同步改四行。如果只用一个长文本框存对话，又很难单独隐藏第 704 条、分页或防止重复发送。**一张工单对应多条消息，这就是一对多关系。** 也允许新工单刚创建、尚无回复。

### 1.2 三次接口请求，看看哪张表变化

| 请求 | 输入 | 数据变化 | 可见结果 |
| --- | --- | --- | --- |
| POST /api/tickets | subject、description、请求唯一键 | 事务中写入 tickets 501、首条 ticket_messages 701 和创建事件 | 返回 201 和工单号。description 仅作为首条消息正文 |
| POST /api/tickets/501/messages | body、请求唯一键 | 增加一条消息，更新工单最近活动时间。已有正文不改 | 同一请求重发只返回原消息 |
| GET /api/tickets/501/messages | 可选游标 before_id 和 limit | 只读。先核验工单归属和角色，再筛选可见范围 | 客户看到 701–703，授权坐席还能看到 704 |

**首版约定**。一个问题对应一个工单、一个对话线程。客户自助、继续追问和转人工复用同一条消息时间线。取消此前草案中重复的 conversations 和 messages 两张表，把 thread_id 放入 tickets。以后若一个对话能拆成多张工单，再单独建会话表。模型检查点保存“上次执行到哪”，不能替代业务消息记录。

## 2. 建表顺序和关系图

| 开发日 | 新增表 | 先解决的问题 |
| --- | --- | --- |
| Day 04 | workspaces、users、departments、workspace_members、subscriptions | 谁登录、属于哪家公司、在这家公司有什么权限、当前套餐是什么 |
| Day 05 | tickets、ticket_messages、ticket_events | 先用手工消息把创建、查询、追加和变更状态跑通 |
| Day 11 | agent_runs | 客户提出问题后，AI 做了哪些查询，停在哪里 |
| Day 18 | approvals、billing_requests、audit_logs | 谁同意了什么、产生了什么结果、怎样避免重复执行 |

共 12 张 MySQL 业务表。前 8 张支撑普通工单功能。第 9 张用于 AI 执行，最后 3 张用于审核。建议分四次创建迁移，避免第一天被全部字段淹没。

下图中，左侧一条记录可以对应右侧多条记录。可选关联和唯一限制以第 4 节字段说明为准。

```mermaid
erDiagram
    workspaces ||--o{ departments : "拥有队列"
    workspaces ||--o{ workspace_members : "拥有成员"
    users ||--o{ workspace_members : "加入公司"
    departments o|--o{ workspace_members : "所属队列"
    workspaces ||--o| subscriptions : "当前订阅"
    workspace_members ||--o{ tickets : "提交"
    workspace_members o|--o{ tickets : "负责"
    departments o|--o{ tickets : "接收"
    tickets ||--o{ ticket_messages : "对话"
    tickets ||--o{ ticket_events : "变更"
    tickets ||--o{ agent_runs : "执行"
    agent_runs ||--o{ approvals : "待审动作"
    approvals ||--o| billing_requests : "批准后创建"
    approvals ||--o| ticket_messages : "正式回复"
    tickets o|--o{ audit_logs : "审计"
```

## 3. 读表前只需要知道的几个词

- **主键（PK）** 唯一标识一行。**外键（FK）** 用另一张表的主键指向它，例如消息的 ticket_id 指向工单 id。**唯一约束（UQ）** 要求指定字段组合不重复。
- **租户** 在这个项目中就是一家使用系统的公司，对应一个 workspace。账号属于自然人，成员关系表示“这个人在这家公司担任什么角色”。张三可以同时加入两家公司，在甲公司是管理员，在乙公司是普通支持人员。
- **索引** 帮助数据库快速找到常查的行。例如按工单翻消息时，使用 (workspace_id, ticket_id, id)。
- **事务** 保证一组操作一起成功或一起撤销。创建工单和写入首条消息必须放在同一事务中。
- **幂等** 指同一次请求多发几次，业务结果仍只有一份。前端重试沿用同一个 Idempotency-Key，服务端比较请求内容后返回已保存的结果。不同内容复用旧键返回 409。

### 所有表共用的字段与约定

| 字段 | MySQL 类型 | 规则 |
| --- | --- | --- |
| id | BIGINT UNSIGNED | 每张表都有，自增主键。下文用 ID 表示同类型的外键 |
| created_at | DATETIME(3) | 每张表都有，创建时填当前 UTC 时间，页面按当地时间显示 |
| updated_at | DATETIME(3) | 可更新的表使用，初值同创建时间，写入时刷新。消息、工单事件、审计日志按追加方式保存，无此列 |
| workspace_id | BIGINT UNSIGNED | 除 workspaces 和 users 外每表必填，指向 workspaces.id |

下表只列各表的专有字段。带 **可空** 的列默认 NULL，其余必填且无默认值，另有说明除外。**成员 ID** 一律指 workspace_members.id，**账号 ID** 才指 users.id。所有文本采用 utf8mb4，精确匹配的外部标识、请求键和校验值使用区分大小写的规则。

**防止误关联**。每张有 workspace_id 的表加 UQ(workspace_id, id)。下文凡指向成员、部门、工单、运行、消息或审批的 FK，均使用 (workspace_id, 对方ID) 引用对方的 (workspace_id, id)。同工单的加强约束见第 5 节。账号、公司引用各自的单列主键。禁止级联删除业务历史，停用账号或成员时保留原记录。

## 4. 逐表字段字典

### 4.1 workspaces 企业工作空间

一家公司一行。例子中星辰科技的 id 是 1001，未来科技是 1002。

| 字段 | 类型 | 含义与限制 |
| --- | --- | --- |
| code | VARCHAR(40) | 企业编号，全局唯一，例如 ws_demo_001 |
| name | VARCHAR(100) | 企业显示名，不用于鉴权 |
| status | VARCHAR(16) | 默认 ACTIVE。SUSPENDED 只允许 Owner 查看暂停原因及联系支持。CLOSED 停止常规访问 |
| suspension_reason | VARCHAR(255) | 可空，暂停原因 |

### 4.2 users 登录账号

一人一行。权限不直接写在这里，同一人在不同企业可以有不同权限。

| 字段 | 类型 | 含义与限制 |
| --- | --- | --- |
| email | VARCHAR(254) | 规范化后全局唯一，用于登录 |
| display_name | VARCHAR(80) | 显示名 |
| password_hash | VARCHAR(255) | 密码哈希，不保存明文，不随接口返回 |
| is_active | BOOLEAN | 默认 TRUE。停用后拒绝访问 |

### 4.3 departments 支持队列

队列就是负责某类问题的一组人。演示时每个工作空间初始化五个队列，便于做数据隔离。

| 字段 | 类型 | 含义与限制 |
| --- | --- | --- |
| code | VARCHAR(32) | SUPPORT、TECH、BILLING、SECURITY、SRE |
| name | VARCHAR(80) | 客户支持、技术支持、计费、安全响应、运维 |
| is_active | BOOLEAN | 默认 TRUE，停用后不再接受新分派 |

唯一约束 (workspace_id, code)。例如 1001 的技术支持部门 id 为 32，1002 的同名部门使用另一 id。

### 4.4 workspace_members 企业成员

账号每加入一个工作空间增加一行。账号 1 在企业 1001 的成员编号可以是 11，在企业 1002 的成员编号可以是 21。登录后先选公司，服务端核对有效成员关系。

| 字段 | 类型 | 含义与限制 |
| --- | --- | --- |
| user_id | ID | FK → users，账号编号 |
| product_role | VARCHAR(24) | FlowDesk 角色，OWNER、ADMIN、SUPPORT_AGENT、BILLING_AGENT、ANALYST |
| service_role | VARCHAR(24) | ServicePilot 角色，CUSTOMER、AGENT、SUPERVISOR、BILLING_REVIEWER、ADMIN，首版每个成员一个角色 |
| department_id | ID | 可空，FK → departments。坐席与专员需绑定队列，客户可空 |
| status | VARCHAR(16) | 默认 INVITED，只有 ACTIVE 能操作，停用为 DISABLED |

唯一约束 (workspace_id, user_id)。索引 (user_id, status)、(workspace_id, department_id, status)。产品权限和客服职责分别检查。例子中张三是产品 Owner，同时以客户身份提问。客服工作台仅开放给相应客服角色，计费申请由有计费权限的专员确认。Analyst 仅看脱敏汇总，不开放原始工单。

### 4.5 subscriptions 当前套餐

每个工作空间最多一条当前订阅，演示时更改到期日即可验证 AI 有没有重新查库。首版不做完整计费账本。

| 字段 | 类型 | 含义与限制 |
| --- | --- | --- |
| plan_code | VARCHAR(16) | STARTER、BUSINESS、ENTERPRISE |
| status | VARCHAR(24) | 演示状态 ACTIVE、CANCEL_AT_END、EXPIRED |
| starts_at | DATETIME(3) | 本期开始时间 |
| ends_at | DATETIME(3) | 本期结束时间，必须晚于开始时间 |

唯一约束 (workspace_id)。订阅卡仅对有效 Owner、Admin、Billing Agent 开放。“套餐规则”查知识库，“这家公司的到期日”查本表。

### 4.6 tickets 工单基本信息

一张工单一行。列表页只取当前状态和标题。创建时后端生成业务编号、会话线程号，初始分类允许为空。

| 字段 | 类型 | 含义与限制 |
| --- | --- | --- |
| ticket_no | VARCHAR(40) | 全局唯一的展示编号，例如 TK-20261217-0501 |
| thread_id | VARCHAR(64) | 全局唯一的对话线程标识，由服务端生成，恢复检查点使用 |
| requester_id | ID | FK → workspace_members，提交人 |
| subject | VARCHAR(200) | 工单标题。首条问题全文写消息表 |
| category | VARCHAR(32) | 可空，主类别，九种取值见第 6 节 |
| priority | CHAR(2) | 可空，P1、P2、P3、P4 |
| status | VARCHAR(24) | 默认 NEW，其他状态见第 6 节 |
| department_id | ID | 可空，FK → departments，实际接收部门 |
| assignee_id | ID | 可空，FK → workspace_members，当前负责人，需有本队列处理权 |
| related_ticket_id | ID | 可空，自引用旧工单。关闭后再次反馈时开新单关联旧单，不得指自己 |
| summary | TEXT | 可空，给坐席的当前摘要，不能当作客户原话或正式回复 |
| resolution | TEXT | 可空，处理结论，进入 RESOLVED 前需记录措施、依据及风险 |
| last_activity_at | DATETIME(3) | 初始为创建时间，追加消息或业务变更时刷新 |
| resolved_at、closed_at | DATETIME(3) | 两列均可空，分别记录解决和关闭时间 |
| version | INT UNSIGNED | 默认 1。并发修改须匹配旧版本，成功后加 1 |
| create_key | VARCHAR(80) | 创建请求唯一键，前端重试保持不变 |
| request_hash | CHAR(64) | 创建参数摘要，发现同键不同请求 |

唯一约束 (workspace_id, requester_id, create_key)。索引 (workspace_id, requester_id, last_activity_at, id)、(workspace_id, department_id, status, last_activity_at, id)。列表里展示 AI 的候选结论时单独标注，正式字段由授权处理人确认。

### 4.7 ticket_messages 工单消息

首条问题、追问、自助建议、人工正式回复和内部备注统一存放。**正式回复的完整待审草稿只存 approvals**，防止客户提前看到。

| 字段 | 类型 | 含义与限制 |
| --- | --- | --- |
| ticket_id | ID | FK → tickets，属于哪张工单 |
| sender_id | ID | 可空，FK → workspace_members。客户、坐席必填，AI 和系统可空 |
| sender_type | VARCHAR(16) | CUSTOMER、STAFF、AI、SYSTEM，由服务端判断 |
| message_type | VARCHAR(24) | QUESTION、FOLLOW_UP、CLARIFY、SELF_SERVICE、REPLY、NOTE、NOTICE |
| visibility | VARCHAR(16) | 默认 INTERNAL。允许展示才写 CUSTOMER。NOTE 只能是 INTERNAL |
| body | TEXT | 脱敏后的正文 |
| citations | JSON | 可空，关联文档编号、版本、标题路径和允许展示的片段 |
| approval_id | ID | 可空，正式人工审核回复关联 approvals。Day 18 再增加本列与外键 |
| message_key | VARCHAR(96) | 同一工单内的消息去重键。客户键绑定发送者，正式回复键由审批编号生成 |
| request_hash | CHAR(64) | 发送者、类型与内容的规范化摘要，同键参数改变则拒绝 |

唯一约束 (workspace_id, ticket_id, message_key)、(workspace_id, approval_id)。索引 (workspace_id, ticket_id, id)。按 id 游标分页，展示时按先后顺序排列。同一条客户消息的实时推送和刷新回放共用一个消息编号。


### 4.8 ticket_events 工单事件

每一次状态变化、分派、交接或客户反馈各写一行。工单表负责“现在”，事件表负责“过去”。无需从模型输出反推业务结果。

| 字段 | 类型 | 含义与限制 |
| --- | --- | --- |
| ticket_id | ID | FK → tickets |
| actor_id | ID | 可空，FK → workspace_members，自动事件可空 |
| event_type | VARCHAR(32) | CREATED、TRIAGED、STATUS_CHANGED、ASSIGNED、HANDOFF、TAKEN_OVER、FEEDBACK |
| before_data、after_data | JSON | 两列均可空，保存变化字段，例如前后状态、建议队列、交接摘要、反馈值和对应任务编号 |
| reason | VARCHAR(500) | 可空，分派、升级、状态变化时必填 |
| event_key | VARCHAR(96) | 同一操作重试使用同一键。反馈可关联回答编号 |

唯一约束 (workspace_id, ticket_id, event_key)。索引 (workspace_id, ticket_id, id)。反馈值 SOLVED、UNSOLVED、HUMAN_REQUESTED。统计时按工单或任务去重，反馈不直接改变正式状态。

客户可见的反馈时间线从 ticket_messages 与允许公开的事件字段合并得到。对外返回数据时按字段白名单筛选，不直接发送内部 before_data 或 after_data。

### 4.9 agent_runs 智能助手任务

一项需要独立得出结果的请求一行。同一故障追问两次仍是同一任务。已完成的答复收到新反馈时，可以在原工单下开启下一次排查任务。完全无关的新问题另开工单。一次任务可以调用模型或工具多次。

| 字段 | 类型 | 含义与限制 |
| --- | --- | --- |
| ticket_id | ID | FK → tickets，从工单读取 thread_id |
| trigger_message_id | ID | FK → ticket_messages，启动任务的原始消息 |
| route | VARCHAR(24) | 可空，KNOWLEDGE、BUSINESS、DIAGNOSIS、HIGH_RISK。直接转人工可空 |
| status | VARCHAR(24) | 默认 RUNNING，另有 WAITING_INPUT、WAITING_REVIEW、HANDED_OFF、COMPLETED、FAILED |
| current_node | VARCHAR(64) | 可空，当前或最后执行的节点 |
| pending_event_id | VARCHAR(128) | 可空，等待中的客户补充或审核事件标识。恢复成功后清空 |
| analysis | JSON | 可空，摘要、候选类别和优先级、风险标记、缺失字段、已尝试步骤、各项剩余次数 |
| evidence | JSON | 可空，文档编号与排名、受控查询的时间和脱敏摘要 |
| trace | JSON | 可空，节点名、工具、耗时、状态、重试和升级原因，不保存模型内部推理 |
| model_config | JSON | 模型、提示词、向量索引和配置版本 |
| input_tokens、output_tokens | INT UNSIGNED | 两列均可空，不可用时显示未知 |
| active_ms | BIGINT UNSIGNED | 默认 0，累计实际运行毫秒数，排除客户和人工等待 |
| started_at、finished_at | DATETIME(3) | 启动时写开始时间，结束时间可空 |

唯一约束 (workspace_id, ticket_id, trigger_message_id)。索引 (workspace_id, ticket_id, id)、(workspace_id, status, started_at)。创建任务时锁定父工单，检查已有活动任务。等待补充时追加新消息并恢复旧任务，避免同时启动两个执行流程。

### 4.10 approvals 工具审核单

一条待审核动作的一个版本一行。审核只决定能否执行指定工具。收到新版本时旧版变为 EXPIRED。

| 字段 | 类型 | 含义与限制 |
| --- | --- | --- |
| ticket_id、run_id | ID | 分别关联工单与 agent_runs，必须来自同一张工单 |
| interrupt_id | VARCHAR(128) | 中间件暂停时的中断编号 |
| tool_name | VARCHAR(48) | send_reviewed_reply 或 submit_billing_request |
| draft_version | INT UNSIGNED | 同一任务同一工具从 1 递增，重新起草创建新版本 |
| proposed_args | JSON | 待审参数快照，仅保留业务必需字段 |
| final_args | JSON | 可空，实际批准的参数。仅回复正文允许审核人编辑 |
| status | VARCHAR(24) | 默认 PENDING，可转 APPROVED、EDITED_APPROVED、REJECTED、EXPIRED |
| reviewer_id | ID | 可空，FK → workspace_members，作出决定后填写 |
| decision_note | VARCHAR(500) | 可空，驳回须写原因 |
| expires_at、decided_at | DATETIME(3) | 到期时间必填，决策时间可空 |
| action_key | VARCHAR(128) | 服务端按工单、任务、工具和草稿版本生成的幂等键 |
| execution_status | VARCHAR(16) | 默认 NOT_RUN，执行后为 SUCCEEDED 或 FAILED。审批通过与写入成功分开记录 |

唯一约束 (workspace_id, action_key)、(workspace_id, run_id, tool_name, draft_version)、(workspace_id, run_id, interrupt_id)。首版一个中断只处理一项动作。索引 (workspace_id, status, created_at)。被拒绝或过期的草稿不产生业务结果。

### 4.11 billing_requests 模拟计费申请

审批单回答“允许提交吗”，计费申请回答“实际提交了哪一份材料”。这张表不代表资金已退回。

| 字段 | 类型 | 含义与限制 |
| --- | --- | --- |
| ticket_id、approval_id | ID | 分别关联 tickets 与 approvals，必须属于同一工单 |
| request_no | VARCHAR(40) | 对客户展示的模拟申请编号，全局唯一 |
| submitted_by | ID | FK → workspace_members，批准提交的计费专员 |
| invoice_no | VARCHAR(64) | 模拟账单编号，不存卡号 |
| charge_date | DATE | 模拟扣款日期 |
| amount | DECIMAL(12,2) | 正数，金额摘要，禁止浮点金额 |
| currency | CHAR(3) | 币种，演示默认 CNY |
| reason | VARCHAR(255) | 申请理由，例如疑似重复扣款 |
| status | VARCHAR(24) | 默认 SUBMITTED，也可为 WITHDRAWN，无退款成功状态 |

唯一约束 (workspace_id, approval_id)，防止同一次批准生成两张申请。索引 (workspace_id, ticket_id, id)。重新提交新申请时还要提示同一账单现有未撤回申请，由专员核对。

### 4.12 audit_logs 操作审计

只追加。工单事件给授权坐席还原处理历史，审计记录给授权管理人员核查权限拒绝、谁批准了操作以及是否成功。客户不可见。

| 字段 | 类型 | 含义与限制 |
| --- | --- | --- |
| actor_id | ID | 可空，FK → workspace_members。系统动作可空 |
| ticket_id | ID | 可空，FK → tickets。越权拒绝只记当前空间内的上下文，不关联他人工单 |
| approval_id | ID | 可空，FK → approvals，审核相关操作填写 |
| action | VARCHAR(64) | 例如 REVIEW_APPROVED、WRITE_SUCCESS、ACCESS_DENIED |
| result | VARCHAR(16) | SUCCESS、DENIED、FAILED、REPLAY |
| request_id | VARCHAR(64) | 贯穿一次接口请求的追踪号 |
| details | JSON | 可空，动作目标、字段变更、原因或结果记录编号的脱敏摘要 |

索引 (workspace_id, ticket_id, created_at)、(workspace_id, request_id)。无已验证空间的登录失败使用服务日志，不伪造 workspace_id。

## 5. 实现时容易遗漏的约束

1. **防止同一公司内挂错工单**。ticket_messages、agent_runs、approvals 各增 UQ(workspace_id, ticket_id, id)。任务的触发消息、审批所属任务、正式回复和计费申请的审批编号均用三列组合外键，前两列固定为本行 workspace_id、ticket_id。审核审计同理，有审批编号时工单编号必填。
2. **处理表之间的依赖**。Day 05 先建没有 approval_id 的消息表。Day 11 建任务表，Day 18 先建审核表，再给消息表补可空的审批列及约束，最后建计费和审计表。无需关闭外键检查。
3. **创建工单**。校验身份 → 判断 create_key → 插入工单、首条消息、创建事件 → 一起提交。写首条消息失败必须一起回滚。相同键且内容一致返回原结果，不同内容返回 409。
4. **审核与重试**。锁定待审记录，校验工作空间、角色、任务、中断、工具、版本与时效。只允许待审状态首次决策。恢复时按 action_key 查询结果，正式回复写 ticket_messages，计费申请写 billing_requests。两种结果互斥，由服务端校验工具类型。业务结果、执行成功标记和审计记录一起提交。若数据库已提交而图尚未继续，重试时读取原结果再恢复，禁止重复写入。
5. **职责分开**。MySQL 管身份、权限、消息、业务结果和审计。SQLite 持久卷保存 LangGraph 检查点。Milvus 存文档块、向量和检索元数据。首版不需要把整个知识库再复制进 MySQL。停止或删除一个测试索引，不应导致客户消息消失。
6. **写接口共同规则**。服务端从已验证身份获取工作空间和当前成员。仅本空间内有权的对象可操作。切换空间后重新校验成员身份。其他空间资源返回 404，同空间动作无权限返回 403，过期版本或同键不同内容返回 409。

## 6. 九种类别、四级优先级、七种状态

**类别说明问题属于哪里，处理路径决定下一步做什么。** 例如“什么时候到期”和“申请退款”都可归入 BILLING，前者查订阅，后者须审核。类别和优先级由 AI 建议，坐席确认。以下五个队列的显示名和代码分别在 departments 中保存。

| 类别 | 通俗解释 | 默认队列 |
| --- | --- | --- |
| ACCOUNT_LOGIN | 登录、改密码、二次验证 | SUPPORT |
| ACCOUNT_ACCESS | 角色权限、菜单不可见 | SUPPORT |
| DATA_IMPORT | CSV 或 Excel 导入错误 | TECH |
| API_INTEGRATION | 接口认证、调用、限流 | TECH |
| WEBHOOK | 回调签名或重复投递 | TECH |
| BILLING | 订阅、账单、退款 | BILLING |
| SECURITY_INCIDENT | 疑似令牌或数据泄露 | SECURITY |
| SERVICE_AVAILABILITY | 平台或多人不可用 | SRE |
| GENERAL | 其他疑问 | SUPPORT |

| 优先级 | 判断示例 | 行动 |
| --- | --- | --- |
| P1 紧急 | 公司整体不可用、疑似数据泄露 | 立即通知人工负责人 |
| P2 高 | 多人核心功能受阻或关键业务无替代办法 | 优先升级人工 |
| P3 普通 | 单人受影响且有替代办法 | 常规排查 |
| P4 低 | 使用咨询、轻微显示问题 | 提供说明 |

| 当前状态 | 含义 | 可转到 |
| --- | --- | --- |
| NEW | 新建 | TRIAGED |
| TRIAGED | 已分类并确认优先级和队列 | IN_PROGRESS、WAITING_CUSTOMER |
| IN_PROGRESS | 正在处理 | WAITING_CUSTOMER、WAITING_INTERNAL、RESOLVED |
| WAITING_CUSTOMER | 等客户信息或验证 | IN_PROGRESS、CLOSED（满足关闭条件） |
| WAITING_INTERNAL | 等内部团队协助 | IN_PROGRESS、WAITING_CUSTOMER、RESOLVED |
| RESOLVED | 已给出解决方案 | CLOSED |
| CLOSED | 已关闭 | 无后继状态，再反馈另开关联单 |

审核中是审批状态，等待模型执行是任务状态，两者均不增加工单状态。正式工单的分派、状态变化由授权人员确认。等待客户超时处理遵循 FD-SOP-003，首版不实现定时关闭任务。

## 7. 从前端操作反查接口与表

下表是 ServicePilot 计划中的接口约定，所有路径统一带 /api 前缀。知识库内 FD-API-002 描述模拟产品的接口，不能直接当作当前项目已提供的后端接口。

| 方法和路径 | 前端意图 | 核心读写 |
| --- | --- | --- |
| POST /api/auth/login | 登录并选择工作空间 | users、workspace_members、workspaces |
| GET /api/me | 当前身份与权限 | 同上，省略密码哈希 |
| POST /api/tickets | 提交第一个问题 | tickets、ticket_messages、ticket_events |
| GET /api/tickets | 分页查询自己的工单或客服队列 | tickets、workspace_members、departments |
| GET /api/tickets/{id} | 获取授权详情与当前状态 | tickets、ticket_events，内部摘要按角色过滤 |
| GET /api/tickets/{id}/messages | 查询消息 | ticket_messages，先按权限筛选再分页 |
| POST /api/tickets/{id}/messages | 客户补充或坐席内部备注 | ticket_messages。正式回复必须走审核 |
| PATCH /api/tickets/{id}/status | 确认分诊或合法变更 | tickets、ticket_events，检查 version |
| PATCH /api/tickets/{id}/assign | 分派或接手 | departments、workspace_members、tickets、ticket_events |
| POST /api/tickets/{id}/runs | 对已存的消息开始分析 | 读取工单、消息与成员，新增 agent_runs |
| GET /api/runs/{id} | 刷新后查看进度 | agent_runs、已公开消息 |
| GET /api/runs/{id}/events | 订阅服务端推送 | 已授权的运行进度与结果，重连不新增任务 |
| POST /api/runs/{id}/resume | 回复 AI 的追问 | 写入补充消息并恢复 WAITING_INPUT 的任务，审批另走专用接口 |
| POST /api/tickets/{id}/feedback | 反馈已解决、未解决或转人工 | ticket_events、agent_runs，需要交接时记录原因 |
| GET /api/approvals | 查询有权审核的动作 | approvals、tickets |
| POST /api/approvals/{id}/decision | 批准、编辑或拒绝 | approvals、agent_runs、audit_logs，批准后按工具类型写一份结果 |

**工具如何复用后端**。查询订阅时，前端展示卡片和 Agent 的 get_subscription_info 调用同一个业务服务。服务检查当前成员能否查看订阅，然后读 subscriptions。无需为了让 Agent 工作而把每个工具公开成 REST 接口。

### 7.1 最小请求示例

以下字段用于对照接口文档页面。以测试账号登录，使用已校验的成员 11 和企业 1001，不在正文里指派企业或发送人。示例编号只表示关联关系，真实开发时读取接口返回的值。

| 步骤 | 对照填写的输入 | 预期结果 |
| --- | --- | --- |
| 第一次提问 | POST /api/tickets，标题 subject 为“同步失败”，description 为“只有我的同步任务失败了”，请求键 demo-create-01 | 返回新工单 id 501、首条消息 id 701、当前状态 NEW |
| 追加问题 | POST /api/tickets/501/messages，正文 body 为“补充一下，错误码是 429”，请求键 demo-msg-02 | 返回下一条消息的编号。查询工单列表仍只有一项新问题 |
| 查询时间线 | GET /api/tickets/501/messages，limit 为 20 | 若还没有 AI 和人工回复，应看到上述两条客户消息 |
| 让 AI 分析 | POST /api/tickets/501/runs，trigger_message_id 传入上一步新消息的编号 | 返回 run_id 与任务状态。已有活跃任务在等补充时改用恢复接口，不重复创建任务 |

## 8. 用五个小测试验收设计

1. 同一账号分别加入 1001 和 1002。切换到 1002 后请求 1001 的工单 501，返回 404，响应里不能出现客户名。
2. 还原第 1 节的四条消息。检查只有一张工单、四条消息，客户只能看到三条，坐席能看到四条。刷新后顺序一致。
3. 对 NEW 工单直接提交 CLOSED，拒绝变更，原状态不变。按合法顺序分诊与指派后再看事件表，能找到操作者和变更原因。
4. 同一任务连续补充两条信息，消息数增加，原 run_id 保持不变。服务器重启后可从同一 thread_id 继续。
5. 两次批准同一模拟计费申请，只有一个申请编号。主管拒绝另一份草稿，客户时间线无该草稿，审计里保留拒绝原因。

业务依据可按 [知识库阅读指南](./RAG阅读指南.md) 中的产品权限、分类、状态和审批文档核对。
