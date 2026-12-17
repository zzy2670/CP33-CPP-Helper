# CP33 三平台便携控制套件

将 CPP、B 站会员购、奇谷米及统一实时控制台放在同一目录。支持 Windows，源码目录可放到任意有写入权限的本地路径（包括含空格的路径）；启动器以自身所在目录解析路径。首次安装需要网络和 **Python 3.11 或 3.12**（建议从 python.org 安装并勾选 Python Launcher / Add to PATH）。无需管理员权限。

## 三步开始

1. 双击 `setup_windows.bat`：默认安装三个平台，分别创建 `.venvs/cpp`、`.venvs/bili`、`.venvs/qigumi`，依赖互相隔离。等待全部显示 ready；失败可重跑。
2. 双击 `start_dashboard.bat`（`start_all.bat` 会同时打开三个平台界面和控制台，请勿重复启动），打开 **http://127.0.0.1:8888/**。脚本会等待服务就绪后打开浏览器，控制台服务在后台运行；终端会打印服务 PID。
3. 在控制台打开各平台界面，使用自己的账号登录，选择活动/场次/票档，完成核对后手动启动任务。仓库不携带任何账号、登录态、个人任务或历史日志。首次显示“未登录”“未配置”是正常状态。

CPP 界面也可用 PowerShell 运行 `./start_cpp.ps1`，地址 http://127.0.0.1:5000/；B 站运行 `./start_bili.ps1`，地址 http://127.0.0.1:7860/；奇谷米运行 `./start_qigumi.ps1` 进入终端菜单。如执行策略拦截脚本，可用 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start_cpp.ps1`，其他脚本同理。奇谷米需在终端“设置”中自行启用 WebUI 并设置访问密码，具体端口以程序提示为准。

安装单个平台：`setup_windows.bat cpp`、`setup_windows.bat bili`、`setup_windows.bat qigumi`。PowerShell 可用 `./setup_windows.ps1 -Platforms cpp,bili`。统一控制台使用 cpp 环境；只装其他平台时需额外安装 cpp 才能运行控制台。安装阶段需要下载依赖，“便携”指源码和运行状态定位不依赖固定盘符，并非预装离线 Python；移动目录后应重新运行安装器重建虚拟环境。

## 目录与控制方式

| 目录 / 入口 | 用途 |
| --- | --- |
| `repos/RanaRun/` | CPP 的 WebUI / TUI、预售与回流工作进程 |
| `repos/biliTickerBuy/` | B 站会员购界面与任务 |
| `repos/Gugugaga/` | 奇谷米终端、可选 WebUI 与研究工具 |
| `repos/qigumi_grabber/__init__.py` | exFAT 下无需目录链接的包兼容层 |
| `dashboard/` | 三平台状态、余量、检查清单、启动入口和进程控制 |
| `.venvs/` | 三个独立 Python 环境（首次安装生成） |
| `tmp/`、`cache/`、`logs/` | 当前目录内的临时文件、缓存及运行日志 |

控制台显示配置、进程及日志状态；账号登录、购票人和订单参数仍由各平台原生界面配置。登录和启用任务均需要用户主动操作。先核对活动、场次、实名人和开售时间，停止旧任务后再调整配置。关闭平台窗口前先在界面停止工作进程；关闭浏览器不会停止控制台服务；可用 `Stop-Process -Id <启动时打印的PID>` 退出该服务。它不会自动结束已启动的平台窗口，可分别关闭。所有服务默认仅绑定本机，请勿通过端口映射暴露到公网。

## 平台状态（2026-12-17 实战记录）

以下为此前实战记录，不是本次打包的实时购票结果，也不保证未来成功。

- **CPP（RanaRun）：主力推荐。** 此前实测 10 秒锁单。包含 `brotli>=1.1.0`、预售活动 ID / `sellStartTime`、UTC+8 开售时间，以及 403/429 指数退避和自动恢复修复。无代理回流建议单进程，请求间隔至少 **1.5–2.0 秒**；不要多进程叠加请求。
- **B 站会员购（biliTickerBuy）：次主力推荐。** 登录前先在手机 B 站 App 完成同人礼仪答题。回流遇 429，建议使用 `--interval 1200 --rate-limit-delay-ms 1500`（毫秒）。含北京时间日期修复，并尊重 `GRADIO_TEMP_DIR` 临时目录设置。
- **奇谷米（Gugugaga）：内置并修复跨时区问题。** 2026-12-17 实测 `orderConfirm` 阶段服务端返回 `code=3001 验签失败`，App 签名已升级。目前适合余量监控/研究，等待上游更新协议后再用于下单。自检通过只说明本地逻辑可运行，不代表服务端签名协议已经恢复。

三个平台的开售时间按北京时间 UTC+8 解释，电脑在其他时区时也按北京时间计算。请保持系统时间同步。遇到限流应降低频率并等待恢复；库存与下单结果以平台最终显示为准。

## 本地验证

在仓库根目录执行（无需账号、不下单）：

```powershell
Push-Location repos/RanaRun
..\..\.venvs\cpp\Scripts\python.exe -m unittest tests/test_cp33_fixes.py
Pop-Location
.\.venvs\bili\Scripts\python.exe -m pip install pytest
Push-Location repos/biliTickerBuy
..\..\.venvs\bili\Scripts\python.exe -m pytest tests/test_cp33_event_dates.py
Pop-Location
Push-Location repos
..\.venvs\qigumi\Scripts\python.exe -m qigumi_grabber --self-test
Pop-Location
```

控制台可用 `./start_dashboard.ps1 -Port 8889 -NoBrowser` 临时换端口，检查 `/`、`/api/overview`、`/api/workers` 后用启动器打印的 PID 停止服务。端口占用时关闭自己先前启动的对应服务，勿终止不明进程。依赖安装失败请检查 Python 版本和网络后重跑安装器；已有环境会重新校验和安装依赖。

## 上游来源与授权

- CPP：[miaowuawa/RanaRun](https://github.com/miaowuawa/RanaRun)，原 LICENSE 保留于 `repos/RanaRun/LICENSE`，根目录保留原导出仓库 LICENSE。
- B 站：[mikumifa/biliTickerBuy](https://github.com/mikumifa/biliTickerBuy)，原 LICENSE 保留于 `repos/biliTickerBuy/LICENSE`。
- 奇谷米：[miaowuawa/Gugugaga](https://github.com/miaowuawa/Gugugaga)，保留上游 README 与源码声明；本次使用的上游快照没有独立 LICENSE 文件，见其来源说明，使用或再分发前应自行确认上游授权。根目录 LICENSE 不替代各子项目的授权条款。

仅供个人学习、研究和非商业使用，不出售服务，不保证抢票成功。请遵守平台规则、相关法律及各上游授权；不得将本套件用于商业倒票。所有修改是在保留上游署名基础上的本地兼容性与便携化修复。

## 隐私与分享

首次运行会在本目录生成账号、配置、登录态、任务和日志，它们已由 `.gitignore` 排除。**不要把运行过的整个文件夹直接压缩给别人**；请从 GitHub 下载干净源码或从已审查提交导出。Git 忽略规则无法清除已被跟踪的文件，也无法保护手工打包的私有文件。仓库不包含虚拟环境、嵌套 Git 仓库或私钥。
