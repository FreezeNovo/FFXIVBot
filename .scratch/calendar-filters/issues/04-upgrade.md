Status: ready-for-agent
Category: enhancement

# 验证旧库兼容与投递连续性

在前三项完成后使用隔离副本验证旧月历隐藏项、既有候选、群日程与旧策略。覆盖重复升级、重启、当天已发送和部分分页已发送，检查投递账本及剩余分页一致。使用 fake MessagingPort。运行 bash scripts/check-linux.sh，更新 WebUI 和运行说明，另记 Windows 副本验收结果。

## Comments

2026-11-28 已完成。合成旧 schema 23 含隐藏月历类别、旧摘要筛选、已发送摘要及部分已发送的分页。[回归](../../../tests/test_calendar_filters.py)在独立副本预演并重复初始化，检查完整性、候选、日程和既有投递记录；使用 fake MessagingPort 验证原剩余页只发送一次。

- Linux 执行 `bash scripts/check-linux.sh`，锁文件和依赖检查通过，162 项测试通过，1 项 Windows 专属测试跳过。
- Windows LTSC 使用解压到临时目录的源码和现有 Python 3.14.7，执行 `uv lock --check --offline --no-python-downloads`、`uv pip check --python <解释器路径>`、`python -m unittest discover -s tests -v`。两项检查及全部 163 项测试通过，临时目录清理完成。正式部署与真实群收件待验收。
