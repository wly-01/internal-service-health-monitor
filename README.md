# 企业内网服务健康巡检系统

Django 提供环境、团队和服务的管理接口。管理员可按需触发 HTTP 巡检，查看巡检记录和每日健康率。Celery Beat 每天安排统计任务，并在固定时间轮换巡检调用 Token。

## Windows 本地运行

使用 Python 3.11–3.13。在项目目录打开 PowerShell，执行：

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe scripts/init_local.py
    .\.venv\Scripts\python.exe manage.py migrate
    .\.venv\Scripts\python.exe manage.py createsuperuser

初始化脚本首次运行会生成本地密钥文件和 Celery 消息目录。后续启动沿用同一份本地密钥，以便读取已经加密存储的 Token。

在三个 PowerShell 窗口中进入项目目录，分别运行：

| 进程 | 命令 |
| --- | --- |
| Django | `.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000` |
| Celery worker | `.\.venv\Scripts\python.exe -m celery -A config worker --pool=solo --loglevel=INFO` |
| Celery Beat | `.\.venv\Scripts\python.exe -m celery -A config beat --loglevel=INFO --schedule .runtime/celerybeat-schedule` |

本地使用 SQLite 和 Celery 文件系统消息传输，无需另外安装 Redis。以上三个进程共享项目目录，启动一个 worker 和一个 Beat 即可。Django 也可以独立处理 CRUD 和按需巡检。

## 巡检工作台

打开 [巡检工作台](http://127.0.0.1:8000/) 并登录。工作台支持管理环境、团队和服务，直接触发巡检，以及查看巡检历史和每日统计。页面右上角可退出，侧栏的「浏览 API」可进入原 API 页面。

## API

打开 [API 首页](http://127.0.0.1:8000/api/)，使用右上角登录入口和刚创建的管理员账号登录。接口仅允许管理员访问。命令行客户端也可以在本地使用 HTTP Basic Authentication。

| 路径 | 用途 |
| --- | --- |
| `/api/environments/` | 环境 CRUD，值为 `dev`、`test` 或 `prod` |
| `/api/teams/` | 负责团队 CRUD |
| `/api/services/` | 服务 CRUD |
| `POST /api/services/{id}/check/` | 发起一次巡检，返回保存的结果 |
| `/api/checks/` | 查看巡检历史 |
| `/api/daily-stats/` | 查看每日服务健康率 |

CRUD 支持列表、详情、新建、更新和删除。环境或团队被服务引用时，删除返回 HTTP 409。删除服务会一并删除该服务的巡检记录和统计。

巡检请求向服务配置的 HTTP(S) 地址发送 GET，带上该服务的 Bearer Token。2xx 计为成功，其他状态码、超时和连接失败均计为失败。检查不跟随重定向，默认连接和读取超时均为 3 秒。探测失败也会写入记录并返回 HTTP 201，可通过响应的 `outcome`、`status_code` 判断目标服务状态。所有 Django 响应带有 `X-Request-Duration-Ms` 请求耗时头。

## 演示

1. 在第四个 PowerShell 窗口启动模拟服务。

       .\.venv\Scripts\python.exe scripts/demo_target.py

2. 登录 API 页面，在 `/api/environments/` 新建 `test` 环境，在 `/api/teams/` 新建团队（如 Platform）。在 `/api/services/` 新建名为 Demo 的服务，关联刚创建的环境、团队，设置 `base_url` 为 `http://127.0.0.1:9001`，`health_path` 为 `/health`。
3. 进入 `/api/services/{id}/check/` 点击 POST，得到 `success`、HTTP 200。在 `/api/services/{id}/` 把 `health_path` 改为 `/unhealthy`，再发起巡检，得到 `http_error`、HTTP 503。改成 `/slow` 后再巡检一次，约 3 秒后得到 `timeout`，状态码为 `null`。
4. 立即把当天的统计任务发送给 worker。在另一个终端运行：

       .\.venv\Scripts\python.exe manage.py shell -c "from django.utils import timezone; from inspection.tasks import aggregate_daily_stats; aggregate_daily_stats.delay(timezone.localdate().isoformat())"

   worker 完成后刷新 `/api/daily-stats/`。若 Demo 当天只做了上述三次检查，预期成功 1 次、总计 3 次、健康率 `0.333333`。再次运行会更新同一个服务当天的统计行。

5. 在本地演示库验证 Token 轮换。把上一步创建的服务 ID 代入第一条命令中的 `pk=1`，将轮换时间回拨一天，再发送轮换任务。worker 执行后刷新服务详情，`token_rotated_at` 会更新。

       .\.venv\Scripts\python.exe manage.py shell -c "from datetime import timedelta; from django.utils import timezone; from inspection.models import Service; from inspection.tasks import rotate_tokens; Service.objects.filter(pk=1).update(token_rotated_at=timezone.now()-timedelta(days=1)); rotate_tokens.delay()"

## 调度与统计口径

- 所有调度使用北京时间。Beat 每天 00:00 汇总前一个自然日，窗口包含起始午夜、排除结束午夜。演示手动运行任务时可以传入日期。
- 每个服务每天一条统计，保存当次汇总时的环境、团队、成功次数和总巡检次数。零次巡检的服务保存 `health_rate: null`。同一日期重新执行会更新已有统计。
- Beat 在 00:00、08:00、16:00 为服务生成新 Token，Fernet 加密后写入数据库。每个时间段内任务重跑时会跳过已经轮换的服务。API 只返回轮换时间。模拟服务用来验证探测流程，真实目标若校验 Token，需要与巡检系统配合处理凭据更新。
- 巡检由 API 按需触发，日统计以落库的巡检记录为输入。

## 验证

    .\.venv\Scripts\python.exe manage.py check
    .\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
    .\.venv\Scripts\python.exe manage.py test
