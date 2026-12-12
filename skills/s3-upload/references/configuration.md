# 配置与用法

## 选择存储目标

在技能目录用 Python 3 创建虚拟环境和仅在不存在时写入的配置。Windows 可将 `python` 换为 `py -3`，macOS/Linux 可用 `python3`。若配置已存在，跳过最后一条命令。

```text
python -m venv .venv
python -c "from pathlib import Path; p=Path.home()/'.config/s3-upload/config.json'; p.parent.mkdir(parents=True, exist_ok=True); p.touch(mode=0o600, exist_ok=False); p.write_bytes(Path('config.example.json').read_bytes())"
```

激活环境后执行 `python -m pip install -r requirements.txt`。PowerShell 使用 `.\.venv\Scripts\Activate.ps1`，bash/zsh 使用 `source .venv/bin/activate`。已有虚拟环境可直接使用对应解释器，不必重新安装。优先使用环境变量，不把凭据粘贴到对话或仓库。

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

在 [主流程](../SKILL.md) 中查看预览、授权和执行命令。JSON 输出每行一个对象，包含批次标识 `batch_id` 和计划摘要 `plan_id`。先预览，再使用同一批次及摘要执行。新批次会生成新键，重放同一批次可能写入同一对象，不用它盲目重试。脚本仍支持单次上传，适用于已明确授权且无需固定预览键的调用。

`--markdown` 只输出图片 `![cover.png](https://...)` 或附件 `[report.pdf](https://...)`，URL 路径按 UTF-8 编码。指定 `--key` 时需要读取对象元数据的权限。存在性查询与上传之间存在并发窗口，如不能接受覆盖，请使用默认随机键。

## 删除弃用的图片或附件

```text
python scripts/upload.py delete --dry-run --url "https://cos-media.example.com/blog/old-cover.png"
python scripts/upload.py delete --url "https://cos-media.example.com/blog/old-cover.png" --expect-plan "<plan_id>"
```

URL 不得含查询、片段或其他配置的域名。可用 `--key` 指定完整键，禁止批量或前缀删除。

删除凭据需要对该对象有删除权限。已开启版本控制的桶通常会添加删除标记并保留历史版本。仍被文章引用的链接在删除后会失效，CDN 可能会在缓存到期前继续提供内容。[腾讯云 COS 删除标记](https://intl.cloud.tencent.com/zh/document/product/436/36716) · [AWS DeleteObject](https://docs.aws.amazon.com/boto3/latest/reference/services/s3/client/delete_object.html)
