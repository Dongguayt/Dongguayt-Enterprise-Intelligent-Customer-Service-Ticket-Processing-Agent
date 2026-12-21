# ServicePilot 模拟测试账号说明

## 1. 测试环境

- 项目：ServicePilot
- 数据库：MySQL 8.0.46
- 数据库名称：servicepilot
- 测试企业：星辰科技、未来科技
- 测试数据来源：database/seed_data.sql

注意：以下账号均为模拟数据，不对应真实用户。

## 2. 企业信息

| workspace_id | 企业编号 | 企业名称 | 状态 |
|---|---|---|---|
| 1001 | ws_demo_001 | 星辰科技 | ACTIVE |
| 1002 | ws_demo_002 | 未来科技 | ACTIVE |

## 3. 用户账号

| user_id | 邮箱 | 显示名称 | is_active |
|---|---|---|---|
| 1 | zhangsan@example.com | 张三 | TRUE |
| 2 | lisi@example.com | 李四 | TRUE |
| 3 | wangwu@example.com | 王五 | TRUE |

注意：当前 password_hash 为演示占位字符串，不能用于登录认证。

## 4. 企业成员关系

| member_id | 用户 | 企业 | product_role | service_role | department_id | status |
|---|---|---|---|---|---|---|
| 11 | 张三 | 星辰科技 | OWNER | CUSTOMER | NULL | ACTIVE |
| 21 | 张三 | 未来科技 | ANALYST | CUSTOMER | NULL | ACTIVE |
| 12 | 李四 | 星辰科技 | SUPPORT_AGENT | AGENT | 32 | ACTIVE |
| 13 | 王五 | 星辰科技 | BILLING_AGENT | BILLING_REVIEWER | 33 | ACTIVE |

## 5. 部门信息

### 星辰科技（workspace_id = 1001）

| department_id | code | name |
|---|---|---|
| 31 | SUPPORT | 客户支持 |
| 32 | TECH | 技术支持 |
| 33 | BILLING | 计费 |
| 34 | SECURITY | 安全响应 |
| 35 | SRE | 运维 |

### 未来科技（workspace_id = 1002）

| department_id | code | name |
|---|---|---|
| 41 | SUPPORT | 客户支持 |
| 42 | TECH | 技术支持 |
| 43 | BILLING | 计费 |
| 44 | SECURITY | 安全响应 |
| 45 | SRE | 运维 |

## 6. 企业订阅信息

| subscription_id | 企业 | plan_code | status | starts_at | ends_at |
|---|---|---|---|---|---|
| 1 | 星辰科技 | BUSINESS | ACTIVE | 2026-12-01 | 2027-01-31 |
| 2 | 未来科技 | ENTERPRISE | ACTIVE | 2026-12-01 | 2027-03-31 |

## 7. 预期数据访问范围

### 张三

张三拥有一个全局用户账号，但加入了两家企业。

- 在星辰科技：拥有 OWNER 产品角色，ServicePilot 客服角色为 CUSTOMER。
- 在未来科技：拥有 ANALYST 产品角色，ServicePilot 客服角色为 CUSTOMER。

访问数据时必须依据当前选择的 workspace_id 和对应的成员关系进行权限校验。

星辰科技的成员权限不能自动继承到未来科技。

### 李四

- 所属企业：星辰科技。
- 产品角色：SUPPORT_AGENT。
- ServicePilot 角色：AGENT。
- 所属部门：技术支持。

可以作为客服坐席处理授权范围内的工单。

### 王五

- 所属企业：星辰科技。
- 产品角色：BILLING_AGENT。
- ServicePilot 角色：BILLING_REVIEWER。
- 所属部门：计费。

负责处理授权范围内的计费审核业务。

## 8. 数据库验证记录

| 验证项目 | 预期结果 |
|---|---|
| 企业数量 | 2 |
| 用户数量 | 3 |
| 部门数量 | 10 |
| 企业成员数量 | 4 |
| 订阅数量 | 2 |
| 张三的用户账号数量 | 1 |
| 张三的企业成员关系数量 | 2 |
| 两家企业拥有相同 TECH 编号 | 允许 |
| 同一用户重复加入同一企业 | 唯一约束拒绝 |
| 跨企业部门关联 | 当前普通外键无法阻止，后续增加企业归属校验 |

## 9. 安全注意事项

1. 所有测试账号均为模拟身份。
2. 不在文档中保存真实密码、API Key 或其他密钥。
3. 不允许仅凭请求参数中的 workspace_id 判断用户权限。
4. 所有业务数据查询必须进行企业隔离。
5. 用户账号状态和企业成员状态必须分别校验。