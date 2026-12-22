---
name: s3-upload
description: 上传博客图片或附件到已配置的 COS、OSS、S3、R2 或兼容存储，生成 Markdown 链接，按明确指定的键或 URL 删除单个云端对象。仅编辑本地文章或移除引用时不操作云端。
---

# S3 文件上传

使用 [上传脚本](scripts/upload.py)（替换 `<skill-dir>`；若技能目录已配置 `.venv`，优先使用对应解释器）。默认按 `~/.config/s3-upload/config.json` 中的 `default_profile` 选择目标，临时切换用 `--profile`。首次使用、切换服务商或排障时读 [配置与用法](references/configuration.md)。**无 Python 或缺少 `boto3` 依赖时**：优先引导安装 [requirements.txt](requirements.txt) 或检查本机已有官方 CLI（如 `aws`、`coscli`、`ossutil`、`rclone`），仍须执行同等的敏感文件核查、目标预览与显式确认，绝不静默跳过安全门禁。

## 预览与确认

1. 只选用户指定的素材，检查文件类型、内容及发布范围。以下 JSON 预览不加载凭据、不访问网络，不加 `--markdown`，以便看到计划与敏感标记。

```text
python "<skill-dir>/scripts/upload.py" --dry-run "./cover.png" "./report.pdf"
```

2. 展示文件、profile、bucket、对象键和公开链接范围，核对用户对该操作及目标的明确授权。未授权或目标不明时先确认（环境提供交互式选择工具时优先调用，否则用简洁文字确认）。扫描为启发式，不能检查压缩包内部或图片中的文字。命中 `sensitive` 时结合 `sensitive_reasons`（`filename` / `content`）暂停并脱敏说明风险，建议更换文件，明确获准后才可传 `--allow-sensitive`。不打印密钥或配置全文。
3. 默认生成唯一键。只有单文件可用 `--key` 指定完整键。脚本先查询指定键，已存在或无法确认时停止。仅在用户明确允许覆盖该对象后用 `--allow-overwrite`。

## 上传与引用

按原顺序、原配置和相同输入重放预览，替换占位符。内容、顺序或目标变化导致校验失败时重新预览并核对授权。

```text
python "<skill-dir>/scripts/upload.py" --batch-id "<batch_id>" --expect-plan "<plan_id>" --markdown "./cover.png" "./report.pdf"
```

- 博客场景需读者可访问的 `public_base_url`。仅在成功上传后返回图片嵌入和附件链接。用户指定文章和位置时再更新稿件。私有上传省略 `--markdown`，返回 JSON 中的 `key` 与 `s3_uri`。
- 批次遇错即停。列出已成功、失败和未尝试项。先核查结果不明的对象，只为仍需上传的文件重新预览，避免重复上传。

## 删除单个对象

仅移除稿件引用时保留对象。真实删除须明确授权，先用已知完整键或所选 `public_base_url` 下的 HTTPS 地址预览，核对 profile、bucket 和完整键。提醒链接失效及缓存影响。保留相同目标并传入计划摘要执行。

```text
python "<skill-dir>/scripts/upload.py" delete --dry-run --key "blog/old.png"
python "<skill-dir>/scripts/upload.py" delete --key "blog/old.png" --expect-plan "<plan_id>"
```

`--url` 和 `--key` 二选一。删除结果不明时先核实，禁止自动重复删除。
