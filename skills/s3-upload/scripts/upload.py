#!/usr/bin/env python3
"""Upload files to S3-compatible storage and generate Markdown links."""

import argparse
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import re
import sys
from urllib.parse import quote, unquote, urlsplit
from uuid import uuid4


DEFAULT_CONFIG = Path.home() / ".config" / "s3-upload" / "config.json"


def text_field(settings, field):
    value = settings.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def https_url(value, field):
    parts = urlsplit(value)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username is not None
        or any(char in value for char in "?#<>")
        or any(char.isspace() for char in value)
        or (field == "endpoint_url" and parts.path not in ("", "/"))
    ):
        raise ValueError(f"{field} must be an HTTPS URL without credentials, query or fragment")
    return value.rstrip("/").replace("(", "%28").replace(")", "%29")


def apply_provider_defaults(profile):
    provider = text_field(profile, "provider").lower() if "provider" in profile else None
    if provider == "cloudflare":
        profile.setdefault("region", "auto")
    region = text_field(profile, "region")
    if not re.fullmatch(r"[a-z0-9-]+", region):
        raise ValueError("region must contain only lowercase letters, digits or hyphens")

    defaults = {
        "tencent": (f"https://cos.{region}.myqcloud.com", "virtual"),
        "aliyun": (f"https://s3.oss-{region}.aliyuncs.com", "virtual"),
        "aws": (None, "auto"),
        "cloudflare": (None, "path"),
    }
    if provider is not None:
        if provider not in defaults:
            raise ValueError("provider must be tencent, aliyun, aws or cloudflare")
        endpoint, style = defaults[provider]
        profile.setdefault("endpoint_url", endpoint)
        profile.setdefault("addressing_style", style)
        if provider != "aws" and profile["endpoint_url"] is None:
            raise ValueError(f"An endpoint_url is required for {provider}")


def load_profile(path, name):
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid JSON in {path} at line {error.lineno}, column {error.colno}") from None

    if not isinstance(config, dict) or not isinstance(config.get("profiles"), dict):
        raise ValueError("Configuration must contain a profiles object")
    name = name or text_field(config, "default_profile")
    profile = config["profiles"].get(name)
    if not isinstance(profile, dict):
        raise ValueError(f"Profile {name!r} is missing or invalid")

    text_field(profile, "bucket")
    apply_provider_defaults(profile)
    if "endpoint_url" not in profile:
        raise ValueError("Set endpoint_url to the S3 service endpoint, or null for AWS S3")
    if profile["endpoint_url"] is not None:
        profile["endpoint_url"] = https_url(text_field(profile, "endpoint_url"), "endpoint_url")
    if "public_base_url" in profile:
        profile["public_base_url"] = https_url(text_field(profile, "public_base_url"), "public_base_url")
    if profile.get("addressing_style", "auto") not in ("auto", "virtual", "path"):
        raise ValueError("addressing_style must be auto, virtual or path")
    if not isinstance(profile.get("prefix", ""), str):
        raise ValueError("prefix must be a string")
    return name, profile


def credential_options(profile):
    if "credentials" not in profile:
        if profile["endpoint_url"] is None:
            return {}
        raise ValueError("A custom endpoint requires explicit credentials in its profile")

    values = profile["credentials"]
    if not isinstance(values, dict):
        raise ValueError("credentials must be an object")
    options = {}
    for field in ("access_key_id", "secret_access_key", "session_token"):
        if field == "session_token" and field not in values:
            continue
        value = text_field(values, field)
        reference = re.fullmatch(r"\$\{([A-Za-z_][A-Za-z_0-9]*)\}", value)
        if reference:
            variable = reference.group(1)
            value = os.environ.get(variable, "")
            if not value.strip():
                raise ValueError(f"Environment variable {variable} is missing or empty")
        options[f"aws_{field}"] = value
    return options


def validate_key(key):
    if (
        not key.strip()
        or key.startswith("/")
        or any(part in (".", "..") for part in key.split("/"))
        or len(key.encode("utf-8")) > 1024
    ):
        raise ValueError("Object key must be nonempty and at most 1024 UTF-8 bytes, with no leading slash or dot segments")


def object_result(name, profile, key):
    bucket = profile["bucket"]
    result = {"status": "planned", "profile": name, "bucket": bucket, "key": key, "s3_uri": f"s3://{bucket}/{key}"}
    if "public_base_url" in profile:
        result["url"] = f"{profile['public_base_url']}/{quote(key)}"
    return result


PRIVATE_FILE = re.compile(
    r"^\.env(?:\..*)?$|credentials?|service-account|id_rsa|id_ed25519|\.(?:pem|key|p12|pfx)$", re.I)
PRIVATE_DATA = re.compile(
    rb"-----BEGIN [^-\n]*PRIVATE KEY-----|://[^\s/:]+:[^\s/@]+@|Bearer\s+\S+"
    rb"|(?:password|secret|api[_-]?key|token|access[_-]?key(?:_id)?)[\"']?\s*[:=]\s*[\"']?\S", re.I)


def fingerprint(stream):
    digest = hashlib.sha256()
    sensitive = False
    tail = b""
    while True:
        chunk = stream.read(1024 * 1024)
        if not chunk:
            break
        digest.update(chunk)
        if not sensitive:
            sensitive = bool(PRIVATE_DATA.search(tail + chunk))
        tail = chunk[-256:]
    return digest.hexdigest(), sensitive


def plan_id(profile, objects, delete):
    # Never serialize credentials into a plan. Bind the ordered list and the endpoint.
    payload = [profile["endpoint_url"], profile["region"], profile.get("addressing_style", "auto"), delete,
               [item for _, item in objects]]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def plan_uploads(args, name, profile):
    if args.key is not None and len(args.files) != 1:
        raise ValueError("--key requires exactly one file")
    if args.markdown and "public_base_url" not in profile:
        raise ValueError("Set public_base_url in this profile to generate Markdown links")
    prefix = profile.get("prefix", "").strip("/")
    uploads = []
    for path in args.files:
        path = path.expanduser()
        if not path.is_file():
            raise ValueError(f"Not a regular file: {path}")
        if path.is_symlink():
            raise ValueError(f"Select the actual file instead of a symlink: {path}")
        path = path.resolve()
        with path.open("rb") as stream:
            checksum, sensitive_content = fingerprint(stream)
        sensitive_reasons = []
        if PRIVATE_FILE.search(path.name):
            sensitive_reasons.append("filename")
        if sensitive_content:
            sensitive_reasons.append("content")
        sensitive = bool(sensitive_reasons)
        if args.key is None:
            suffix = hashlib.sha256(f"{args.batch_id}:{len(uploads)}:{checksum}".encode()).hexdigest()[:32]
            key = f"{suffix}/{path.name}"
            if prefix:
                key = f"{prefix}/{key}"
        else:
            key = args.key
        validate_key(key)
        item = object_result(name, profile, key)
        if key.endswith("/"):
            raise ValueError("Use an object key without a trailing slash")
        item.update(file=str(path), sha256=checksum, sensitive=sensitive,
                    explicit_key=args.key is not None, batch_id=args.batch_id)
        if sensitive_reasons:
            item["sensitive_reasons"] = sensitive_reasons
        if "url" in item:
            label = re.sub(r"([\\\[\]<>`*_~&])", r"\\\1", " ".join(path.name.splitlines()))
            image = (mimetypes.guess_type(path.name)[0] or "").startswith("image/")
            item["markdown"] = f"{'!' if image else ''}[{label}]({item['url']})"
        uploads.append((path, item))
    return uploads


def plan_delete(args, name, profile):
    key = args.key
    if args.url is not None:
        base_url = profile.get("public_base_url")
        if base_url is None:
            raise ValueError("Set public_base_url in this profile or delete by --key")
        prefix = base_url + "/"
        if not args.url.startswith(prefix) or any(char in args.url for char in "?#"):
            raise ValueError("The URL must match this profile's public_base_url and contain no query or fragment")
        encoded_key = args.url[len(prefix):]
        if re.search(r"%(?![0-9A-Fa-f]{2})", encoded_key):
            raise ValueError("The URL contains an invalid percent escape")
        key = unquote(encoded_key, errors="strict")
    validate_key(key)
    if key.endswith("/"):
        raise ValueError("Provide the full key of a single object")
    return object_result(name, profile, key)


def report(item, markdown_only=False):
    print(item["markdown"] if markdown_only else json.dumps(item, ensure_ascii=False), flush=True)


def run_operations(profile, credentials, objects, delete, markdown_only, allow_overwrite=False):
    try:
        import boto3
        from botocore.config import Config
        from botocore.exceptions import BotoCoreError, ClientError
    except ImportError:
        print("Install boto3 with the skill's requirements.txt first.", file=sys.stderr)
        return 1

    options = {
        "signature_version": "s3v4",
        "s3": {"addressing_style": profile.get("addressing_style", "auto")},
        "retries": {"mode": "standard", "total_max_attempts": 1 if delete else 3},
        "ignore_configured_endpoint_urls": True,
    }
    if profile["endpoint_url"]:
        options["request_checksum_calculation"] = "when_required"
        options["response_checksum_validation"] = "when_required"

    location = "S3 client setup"
    operation = "Delete" if delete else "Upload"
    index = -1
    try:
        client = boto3.client(
            "s3",
            endpoint_url=profile["endpoint_url"],
            region_name=profile["region"],
            config=Config(**options),
            **credentials,
        )
        for index, (path, item) in enumerate(objects):
            if delete:
                location = item["s3_uri"]
                response = client.delete_object(Bucket=item["bucket"], Key=item["key"])
                item["status"] = "deleted"
                if response.get("DeleteMarker"):
                    item["delete_marker"] = True
            else:
                location = str(path)
                if item["explicit_key"] and not allow_overwrite:
                    try:
                        client.head_object(Bucket=item["bucket"], Key=item["key"])
                    except ClientError as error:
                        if error.response.get("Error", {}).get("Code") not in ("404", "NotFound", "NoSuchKey"):
                            raise
                    else:
                        print("Object exists. Confirm replacement before --allow-overwrite.", file=sys.stderr)
                        return 1
                content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                with path.open("rb") as stream:
                    if fingerprint(stream)[0] != item["sha256"]:
                        raise ValueError("File changed after inspection")
                    stream.seek(0)
                    client.upload_fileobj(stream, item["bucket"], item["key"], ExtraArgs={"ContentType": content_type})
                item["status"] = "uploaded"
            report(item, markdown_only)
    except ClientError as error:
        code = error.response.get("Error", {}).get("Code", "")
        if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", code):
            code = "ClientError"
        print(f"{operation} failed for {location}: {code}", file=sys.stderr)
    except (BotoCoreError, OSError, ValueError) as error:
        print(f"{operation} failed for {location}: {type(error).__name__}", file=sys.stderr)
    else:
        return 0
    for _, pending in objects[index + 1:]:
        print(f"Not attempted: {pending['key']}", file=sys.stderr)
    return 1


def main():
    argv = sys.argv[1:]
    delete = argv[:1] == ["delete"]
    parser = argparse.ArgumentParser(
        prog=None if not delete else f"{Path(sys.argv[0]).name} delete",
        description="Delete one object from a configured bucket." if delete else __doc__,
        epilog=None if delete else "Use %(prog)s delete --help to see the object deletion options.",
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help=f"JSON config (default: {DEFAULT_CONFIG})")
    parser.add_argument("--profile", help="Storage profile; defaults to default_profile in config")
    parser.add_argument("--dry-run", action="store_true", help="Show targets without loading credentials or making requests")
    parser.add_argument("--expect-plan", help="Require this exact plan_id from a JSON dry-run")
    if delete:
        target = parser.add_mutually_exclusive_group(required=True)
        target.add_argument("--key", help="Exact object key to delete")
        target.add_argument("--url", help="Object URL under this profile's public_base_url")
        args = parser.parse_args(argv[1:])
    else:
        parser.add_argument("files", nargs="+", type=Path, help="Local files to upload")
        parser.add_argument("--key", help="Exact object key for one file; may overwrite an existing object")
        parser.add_argument("--markdown", action="store_true", help="Print Markdown embeds and links instead of JSON")
        parser.add_argument("--batch-id", help="Reuse a preview batch_id with --expect-plan")
        parser.add_argument("--allow-sensitive", action="store_true", help="After explicit approval only")
        parser.add_argument("--allow-overwrite", action="store_true", help="Allow replacing the specified --key")
        args = parser.parse_args(argv)
        if args.batch_id is not None and not re.fullmatch("[a-f0-9]{32}", args.batch_id):
            parser.error("Invalid --batch-id")
        if args.batch_id and not args.dry_run and not args.expect_plan:
            parser.error("Reusing --batch-id requires --expect-plan")
        if args.allow_overwrite and not args.key:
            parser.error("--allow-overwrite requires --key")
        args.batch_id = args.batch_id or uuid4().hex

    try:
        name, profile = load_profile(args.config.expanduser(), args.profile)
        objects = [(None, plan_delete(args, name, profile))] if delete else plan_uploads(args, name, profile)
        digest = plan_id(profile, objects, delete)
        if args.expect_plan is not None and digest != args.expect_plan:
            raise ValueError("Plan changed. Preview again before proceeding.")
        for _, item in objects:
            item["plan_id"] = digest
        if not args.dry_run:
            if not delete and not args.allow_sensitive and any(item["sensitive"] for _, item in objects):
                raise ValueError("Possible sensitive upload. Review JSON --dry-run before --allow-sensitive.")
            credentials = credential_options(profile)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2

    markdown_only = not delete and args.markdown
    if args.dry_run:
        for _, item in objects:
            report(item, markdown_only)
        return 0
    return run_operations(profile, credentials, objects, delete, markdown_only,
                          allow_overwrite=getattr(args, "allow_overwrite", False))


if __name__ == "__main__":
    sys.exit(main())
