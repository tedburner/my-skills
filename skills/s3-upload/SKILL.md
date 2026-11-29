---
name: s3-upload
description: 管理博客和 Markdown 文章的图片与附件。上传本地文件到腾讯云 COS、阿里云 OSS、AWS S3、Cloudflare R2 或已配置的 S3 兼容存储，生成 Markdown 图片嵌入和附件链接，按链接或对象键删除指定云端文件。
---

# S3 文件上传

默认读取 `~/.config/s3-upload/config.json`，由其中的 `default_profile` 选择存储目标。用户指定其他已配置的目标时用 `--profile` 临时切换。首次配置、服务商参数和脚本用法见 [配置与用法](references/configuration.md)。

## 上传并嵌入博客

确认用户要上传的本地图片或附件，包括当前任务已生成的文件。博客场景使用 `--markdown`，返回可直接粘贴的图片嵌入和附件链接。如果用户指定了要编辑的文章和插入位置，使用生成的 Markdown 更新稿件。目标配置需要填写读者可访问的 `public_base_url`。

```bash
~/.config/s3-upload/.venv/bin/python /path/to/s3-upload/scripts/upload.py --markdown ./cover.png ./report.pdf
```

默认在配置的前缀下为每个文件生成唯一对象键。`--key` 为单个文件指定完整对象键，覆盖授权不明确时先确认。普通输出为逐行 JSON，包含 `key` 和 `s3_uri`，配有访问域名时还包含 `url` 和 `markdown`。批次遇到错误即停止，保留并报告已上传项。排查后只重试仍需上传的文件。

## 处理弃用的素材

用户明确要求删除某个云端文件时，从已有上传结果取得完整对象键，或从 Markdown 提取 HTTPS 地址。用 `delete --key` 或 `delete --url` 操作单个对象。URL 必须属于所选配置的 `public_base_url`。目标或删除授权不明确时，先用 `--dry-run` 核对存储桶和对象键，再确认真实删除。仅从稿件移除引用时保留云端对象。
