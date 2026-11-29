# 配置与用法

## 选择存储目标

在技能目录执行命令创建本地配置和 Python 环境。示例配置不会覆盖已有的 `config.json`。

```bash
mkdir -p ~/.config/s3-upload
(umask 077; set -C; cat config.example.json > ~/.config/s3-upload/config.json)
python3 -m venv ~/.config/s3-upload/.venv
~/.config/s3-upload/.venv/bin/python -m pip install -r requirements.txt
```

修改 `default_profile` 即可切换日常使用的目标，例如从 `"tencent"` 改成 `"aliyun"`、`"aws"` 或 `"cloudflare"`。每组配置的名称可自定，由组内的 `provider` 决定采用哪套默认参数。`--profile <名称>` 可以临时切换，`--config <路径>` 可以指定另一份配置文件。

| `provider` | 需要填写的连接参数 | 默认连接方式 |
| --- | --- | --- |
| `tencent` | `bucket`（含 APPID 后缀）和 `region`（例如 `ap-guangzhou`） | 区域 COS Endpoint，虚拟主机寻址 |
| `aliyun` | `bucket` 和 `region`（例如 `cn-hangzhou`） | 区域 OSS S3 Endpoint，虚拟主机寻址 |
| `aws` | `bucket` 和桶所在的 `region` | AWS 区域 Endpoint，自动寻址 |
| `cloudflare` | `bucket` 和 `endpoint_url`（例如 `https://<account-id>.r2.cloudflarestorage.com`） | `auto` 地域，路径寻址 |

可显式填写 `endpoint_url` 和 `addressing_style` 覆盖默认值。其他 S3 兼容存储可省略 `provider`，显式填写 `bucket`、`region` 和 `endpoint_url`。OSS 要按账号和地域核对 S3 兼容 Endpoint，中国内地部分账号可能需要单独配置自定义域名。[腾讯云 COS 的 S3 配置](https://intl.cloud.tencent.com/zh/document/product/436/34688) · [阿里云 OSS 的 AWS SDK 配置](https://www.alibabacloud.com/help/en/oss/developer-reference/use-aws-sdks-to-access-oss) · [Cloudflare R2 的 boto3 示例](https://developers.cloudflare.com/r2/examples/aws/boto3/)

配置中的 `credentials.access_key_id` 和 `credentials.secret_access_key` 支持明文或 `${变量名}`。腾讯云的两个值分别取 SecretID 和 SecretKey。临时凭据可填写 `credentials.session_token`。原生 AWS S3 省略 `credentials` 时使用 boto3 默认凭据链，可通过 `AWS_PROFILE` 选择本机 AWS 配置。保存明文凭据时将文件留在本机（Unix 下使用 `chmod 600`）。技能目录内的 `config.json` 已被 Git 忽略。

## 上传并粘贴到博客

把 `public_base_url` 改为博客读者可访问的 HTTPS 地址，例如桶的公开访问域名或已经配置好的 CDN 域名。允许包含固定路径，脚本会在其后原样拼接编码后的对象键，因此域名或 CDN 路径需要对应桶内的同名对象。上传沿用现有访问权限。仅需上传私有文件时可移除 `public_base_url`，使用普通输出查询对象键。

```bash
~/.config/s3-upload/.venv/bin/python scripts/upload.py --markdown ./cover.png ./report.pdf
```

图片输出 `![cover.png](https://...)`，PDF 等附件输出 `[report.pdf](https://...)`。未指定 `--key` 时，每次上传都会在可选的 `prefix` 下生成唯一对象键，预览也会重新生成随机部分。要预览固定路径，上传时和预览时传相同的 `--key`。

## 删除弃用的图片或附件

使用 Markdown 括号内的 URL 或上传结果里的完整 `key`。以下示例先预览，再删除所选配置中对应的云端对象。

```bash
~/.config/s3-upload/.venv/bin/python scripts/upload.py delete --dry-run --url 'https://cos-media.example.com/blog/old-cover.png'
~/.config/s3-upload/.venv/bin/python scripts/upload.py delete --url 'https://cos-media.example.com/blog/old-cover.png'
~/.config/s3-upload/.venv/bin/python scripts/upload.py delete --key 'blog/obsolete.pdf'
```

删除凭据需要对该对象有删除权限。已开启版本控制的桶通常会添加删除标记并保留历史版本。仍被文章引用的链接在删除后会失效，CDN 可能会在缓存到期前继续提供内容。[腾讯云 COS 删除标记](https://intl.cloud.tencent.com/zh/document/product/436/36716) · [AWS DeleteObject](https://docs.aws.amazon.com/boto3/latest/reference/services/s3/client/delete_object.html)
