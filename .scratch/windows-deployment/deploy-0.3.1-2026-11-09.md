# Windows 0.3.1 覆盖部署记录

日期：2026-11-09（Asia/Shanghai）。用户明确授权提交更改并覆盖部署到`win-ltsc`的`D:\FFXIVBot`；另明确确认开启月历“其他运营活动”分类。代码提交`878e134b4a7beab0a8441956cdfac044ca209482`，部署后的文档验收另行提交。Git只作本地提交，未推送origin。

## 部署前与 Windows 离线验证

- 指定目录已有0.3.0、schema22及可用Windows Python3.14.7；历史版本目录已不存在。没有应用进程、20036监听或相关计划任务，运行锁可取得；数据库quick_check及外键正常，投递账本为空。
- 由已提交源码生成独立Windows部署包，上传到`D:\FFXIVBot-deploy-20261109-b63f8a2d`，解压到该目录的`extracted\FFXIVBot-0.3.1-windows`。校验ZIP SHA256、提交身份及manifest中110个文件。该阶段未覆盖生产目录，也不放入真实连接配置或数据。
- 使用目标现有Windows环境完成`uv lock --check --offline --no-python-downloads`、`uv pip check`，31个安装包兼容。
- 首次SSH测试未设置启动器的UTF-8环境，165项中12项因默认GBK读取UTF-8 fixture/日志而报UnicodeDecodeError；未据此继续部署。随后按`scripts/start-windows.ps1`既有设置显式使用`PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8`，运行`python -m unittest discover -s tests -v`：**165项全部通过**，包含Windows .NET/msvcrt锁互操作，约41秒。手动运行文档已同步此环境要求。

## 冷备、预演与覆盖

- 备份：`D:\FFXIVBot-backups\20261109-b63f8a2d`。ACL关闭继承，仅保留当前部署用户、SYSTEM、Administrators完全访问。`previous-project`包含覆盖前项目文件、完整data与.env；不复制虚拟环境、缓存及系统锁。原虚拟环境留在目标且继续使用，依赖版本未变。
- 持有目标运行锁，在真实库独立副本`migration-preview.sqlite3`预演22→23。按所有35张原有表的原列、稳定排序与内容摘要逐项比较；仅排除预期变化的schema版本/迁移记录及last_started_at。预演和覆盖后实际迁移均通过，原字段/账本不变，`.env`与冷备逐字节相同。
- 按manifest覆盖110个项目文件及包清单，保留`.env`、data、logs和.venv。执行`uv sync --locked --offline --no-python-downloads`及依赖检查。迁移真实库并验证完整性/外键与上述原有状态保留。自动版本化`.pre-v22-to-v23.bak`同时保留。
- 初始覆盖报告：备份目录的`deployment.json`及目标`DEPLOYMENT.json`；运行核验摘要位于备份目录的`live-verification.json`。这些文件不含连接凭据或群号。私密冷备仍含真实业务状态，不能上传仓库。

## 启动与实际核验

- 通过Windows CIM创建独立cmd/Python进程，工作目录为`D:\FFXIVBot`，UTF-8环境与启动器一致；启动`-m ff14_app.main`，输出重定向到`data\logs\deployment-stdout.log`与`deployment-stderr.log`。新SSH会话已确认应用持续运行。没有创建或更改开机自启任务。
- 唯一应用监听为`127.0.0.1:20036`。`/healthz`、`/`、`/access`、`/settings`、`/sources`、`/articles`、`/news`、`/deliveries`均HTTP200；四个P3页面均包含共享管理布局。Windows页面验证采用本机HTTP/HTML，Linux浏览器视觉验证见此前修复记录。
- 运行库schema23、quick_check=ok、外键错误0；三类官方列表HTTP200/连续失败0，国服正文健康恢复正常。既有网关连接日志确认成功；额外临时连接仅调用OneBot`get_status`，返回online/good后立即关闭，没有发送API或试发消息。
- 394486由正常有界正文队列复查产生`china-time-v4`候选，`end_at=NULL`、`end_condition=8.0版本更新维护前`，逐篇核实有效。最初仍因已有月历“其他运营活动”分类关闭而隐藏；经用户明确确认后，通过本机管理API开启该分类，页面验证活动名称、结束待定提示和原文条件均可见。此开关不改变群摘要、维护或公告策略。
- 392112已变为`manual_only` / `china-time-v4`，保留官方跳转入口，不再将明确跳转的空正文当作普通失败，也不声称已抓取石之家内容。
- 采样投递账本仍为空；本次未手动试发QQ消息。现有群策略已由正常workers接管，不能把进程启动与provider健康等同于实际群收件验收。

## 回退与剩余边界

需要回退时先停止此目录的应用、保留当前库与WAL/SHM、确认没有另一个网关运行，再按[部署指南](../../WINDOWS-DEPLOYMENT.md#7-停止更新与恢复)使用`previous-project`的旧代码和匹配schema22备份，在新路径演练恢复；不要把schema23库交给0.3.0。备份后新增的投递状态不能忽略，须先核查以避免重发。

本次不修改NapCat/Koishi、不调整防火墙或扩大WebUI监听。开机自启保持未配置；系统重启、长时间离线/强杀、长期运行与本次部署真实群收件仍未验收。
