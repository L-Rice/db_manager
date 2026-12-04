# 数据库实例管理系统（笔试方案 A）

技术栈：**Python + Django + DRF + Celery + Redis + cryptography(Fernet)**

用于管理企业内部数据库实例，包含 **实例 / 集群 / 部门** 三层模型，提供 RESTful CRUD、  
TCP 端口探测、定时密码轮换（12h）、每日统计（00:00）与请求耗时统计中间件。

## 一、快速启动

```bash
cd D:\Sofware\projects\db_manager

# 1. 建议使用虚拟环境
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux/Mac

pip install -r requirements.txt

# 2. 需要 Redis 作为 Celery broker（本机默认 redis://localhost:6379/0）
#    可用环境变量覆盖：CELERY_BROKER_URL / CELERY_RESULT_BACKEND

# 3. 初始化
python manage.py migrate
python manage.py createsuperuser

# 4. 启动（三个终端）
python manage.py runserver            # Web/API
celery -A db_manager worker -l info   # Celery worker
celery -A db_manager beat -l info     # Celery beat（定时调度）
```

## 二、目录结构

```
db_manager/
├── manage.py
├── requirements.txt
├── db_manager/
│   ├── settings.py        # 全局配置（含 Celery、Fernet 密钥）
│   ├── celery.py          # Celery 应用 + beat 定时调度
│   ├── urls.py / wsgi.py / asgi.py
└── core/
    ├── models.py          # Department / Cluster / DBInstance / InstanceCredential
    │                      # / RequestLog / DailyInstanceStat
    ├── serializers.py     # DRF 序列化器（密码只写、自动生成初始密码）
    ├── views.py           # CRUD ViewSet + probe / decrypt / rotate / 统计查询
    ├── urls.py            # 路由
    ├── middleware.py      # 笔试题5：请求耗时统计中间件
    ├── tasks.py           # 笔试题3/4：密码轮换 + 每日统计任务
    ├── admin.py           # Admin 后台
    ├── services/probe.py  # TCP 探测实现
    └── utils/crypto.py    # Fernet 加密/解密工具
```

## 三、数据模型

| 模型                   | 说明                                    |
| -------------------- | ------------------------------------- |
| `Department`         | 部门（支持树形上级部门）                          |
| `Cluster`            | 集群，归属部门，带环境（生产/预发/测试）                 |
| `DBInstance`         | 数据库实例：类型、host:port（唯一约束）、状态、当前账号+加密密码 |
| `InstanceCredential` | 凭证历史：每次轮换都追加一条加密记录，可审计                |
| `RequestLog`         | 请求耗时日志（中间件写入）                         |
| `DailyInstanceStat`  | 每日统计（日期+部门+集群 唯一，任务重跑幂等）              |

## 四、API 一览（前缀 `/api`）

| 方法                   | 路径                                                      | 说明                                                       |
| -------------------- | ------------------------------------------------------- | -------------------------------------------------------- |
| GET/POST             | `/api/departments/`                                     | 部门列表/创建                                                  |
| GET/PUT/PATCH/DELETE | `/api/departments/{id}/`                                | 部门详情/修改/删除                                               |
| GET/POST             | `/api/clusters/`                                        | 集群列表/创建                                                  |
| GET/PUT/PATCH/DELETE | `/api/clusters/{id}/`                                   | 集群详情/修改/删除                                               |
| GET/POST             | `/api/instances/`                                       | 实例列表/创建（创建时给 `initial_password` 或留空自动生成；密码加密入库，接口不回显）    |
| GET/PUT/PATCH/DELETE | `/api/instances/{id}/`                                  | 实例详情/修改/删除                                               |
| GET/POST             | `/api/instances/{id}/probe/`                            | **TCP 端口探测**，返回 reachable / latency_ms / error；不可达返回 502 |
| GET                  | `/api/instances/{id}/decrypt-password/`                 | 解密查看当前密码（生产需加管理员鉴权+审计）                                   |
| POST                 | `/api/instances/{id}/rotate-password/`                  | 手动触发密码轮换                                                 |
| GET                  | `/api/stats/daily/?date=&department=&dimension=cluster` | 查询每日统计                                                   |
| GET                  | `/admin/`                                               | Django 管理后台                                              |

实例列表支持过滤：`?db_type=mysql&cluster=1&status=online&search=关键字`

示例：

```bash
# 创建部门 -> 集群 -> 实例
curl -X POST http://127.0.0.1:8000/api/departments/ -H "Content-Type: application/json" \
     -d '{"name": "交易平台部", "code": "trade"}'
curl -X POST http://127.0.0.1:8000/api/clusters/ -H "Content-Type: application/json" \
     -d '{"name": "交易MySQL主库", "env": "prod", "department": 1, "region": "shanghai"}'
curl -X POST http://127.0.0.1:8000/api/instances/ -H "Content-Type: application/json" \
     -d '{"name": "pay-master", "db_type": "mysql", "host": "127.0.0.1",
          "port": 3306, "cluster": 1, "username": "app_user"}'

# TCP 探测
curl http://127.0.0.1:8000/api/instances/1/probe/
# {"reachable": true, "host": "127.0.0.1", "port": 3306, "latency_ms": 0.35, "error": null}
```

## 五、Celery 定时任务（笔试题 3、4）

| 任务                                         | 调度                      | 说明                                                                                      |
| ------------------------------------------ | ----------------------- | --------------------------------------------------------------------------------------- |
| `core.tasks.rotate_all_instance_passwords` | 每天 00:00 / 12:00（每 12h） | 生成 20 位强随机密码（大小写+数字+符号），Fernet 加密后更新实例当前密码，并追加一条 `InstanceCredential` 历史记录；单实例失败不影响其他实例 |
| `core.tasks.collect_daily_instance_stats`  | 每天 00:00                | 按「部门」和「部门+集群」两个维度统计实例数，`update_or_create` 写入 `DailyInstanceStat`，幂等可重跑                  |

> 密码轮换任务中已留 TODO：生产环境需在加密记录之外，调用真实数据库执行  
> `ALTER USER ... IDENTIFIED BY ...` 完成实际密码变更。

## 六、请求耗时中间件（笔试题 5）

`core.middleware.RequestTimingMiddleware`，位于中间件栈最外层：

1. `time.perf_counter()` 计算每个请求的处理耗时；
2. 响应头写入 `X-Request-Duration-Ms`；
3. 输出 INFO 日志，并落库 `RequestLog`（含异常请求）；
4. 统计失败（如落库异常）不影响业务请求。

## 七、密码加密方案

- 算法：Fernet（AES-128-CBC + HMAC-SHA256），密钥来自 `settings.FERNET_KEY`  
  （默认由 `SECRET_KEY` 派生，生产环境通过环境变量注入独立密钥）；
- 数据库中仅存密文（`BinaryField`），Admin 与 API 均不回显明文；
- 解密入口仅保留 `decrypt-password` 演示接口，生产环境应限管理员 + 审计。

## 八、测试

```bash
python manage.py test core
```

内置测试覆盖：加密/解密、随机密码强度、TCP 探测（本地起临时 socket）、统计任务幂等性。
