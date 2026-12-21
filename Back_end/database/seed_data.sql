USE servicepilot;

-- 开启事务
START TRANSACTION;


-- ==========================================
-- 1. 创建两家企业
-- ==========================================

INSERT INTO workspaces
(id, code, name, status)
VALUES
(1001, 'ws_demo_001', '星辰科技', 'ACTIVE'),
(1002, 'ws_demo_002', '未来科技', 'ACTIVE');


-- ==========================================
-- 2. 创建三个用户账号
-- ==========================================

INSERT INTO users
(id, email, display_name, password_hash, is_active)
VALUES
(1, 'zhangsan@example.com', '张三',
 'DEMO_HASH_NOT_FOR_LOGIN', TRUE),

(2, 'lisi@example.com', '李四',
 'DEMO_HASH_NOT_FOR_LOGIN', TRUE),

(3, 'wangwu@example.com', '王五',
 'DEMO_HASH_NOT_FOR_LOGIN', TRUE);


-- ==========================================
-- 3. 创建部门
-- 星辰科技：31-35
-- 未来科技：41-45
-- ==========================================

INSERT INTO departments
(id, workspace_id, code, name, is_active)
VALUES

-- 星辰科技
(31, 1001, 'SUPPORT', '客户支持', TRUE),
(32, 1001, 'TECH', '技术支持', TRUE),
(33, 1001, 'BILLING', '计费', TRUE),
(34, 1001, 'SECURITY', '安全响应', TRUE),
(35, 1001, 'SRE', '运维', TRUE),

-- 未来科技
(41, 1002, 'SUPPORT', '客户支持', TRUE),
(42, 1002, 'TECH', '技术支持', TRUE),
(43, 1002, 'BILLING', '计费', TRUE),
(44, 1002, 'SECURITY', '安全响应', TRUE),
(45, 1002, 'SRE', '运维', TRUE);


-- ==========================================
-- 4. 创建企业成员关系
-- ==========================================

INSERT INTO workspace_members
(
    id,
    workspace_id,
    user_id,
    product_role,
    service_role,
    department_id,
    status
)
VALUES

-- 张三：星辰科技 Owner，同时以客户身份提问
(11, 1001, 1, 'OWNER', 'CUSTOMER', NULL, 'ACTIVE'),

-- 张三：未来科技 Analyst
(21, 1002, 1, 'ANALYST', 'CUSTOMER', NULL, 'ACTIVE'),

-- 李四：星辰科技技术支持坐席
(12, 1001, 2, 'SUPPORT_AGENT', 'AGENT', 32, 'ACTIVE'),

-- 王五：星辰科技计费专员
(13, 1001, 3, 'BILLING_AGENT', 'BILLING_REVIEWER', 33, 'ACTIVE');


-- ==========================================
-- 5. 创建企业订阅
-- ==========================================

INSERT INTO subscriptions
(
    id,
    workspace_id,
    plan_code,
    status,
    starts_at,
    ends_at
)
VALUES

(1, 1001, 'BUSINESS', 'ACTIVE',
 '2026-12-01 00:00:00.000',
 '2027-01-31 23:59:59.999'),

(2, 1002, 'ENTERPRISE', 'ACTIVE',
 '2026-12-01 00:00:00.000',
 '2027-03-31 23:59:59.999');


-- 提交事务
COMMIT;