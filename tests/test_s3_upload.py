from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SKILL = Path(__file__).resolve().parents[1] / "skills/s3-upload"
UPLOAD = runpy.run_path(str(SKILL / "scripts/upload.py"))


class ClientError(Exception):
    def __init__(self, code):
        self.response = {"Error": {"Code": code}}


class Upload(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "中文 [a](b).png"
        self.file.write_bytes(b"fixture")
        self.sdk = Mock()
        self.client = self.sdk.client.return_value
        modules = {"boto3": self.sdk, "botocore": Mock(), "botocore.config": Mock(),
                   "botocore.exceptions": Mock(ClientError=ClientError, BotoCoreError=RuntimeError)}
        patcher = patch.dict(sys.modules, modules)
        patcher.start()
        self.addCleanup(patcher.stop)

    def invoke(self, *args, expected=0, profile="aws"):
        stdout, stderr = StringIO(), StringIO()
        argv = ["upload.py", *map(str, args), "--config", str(SKILL / "config.example.json"), "--profile", profile]
        with patch.object(sys, "argv", argv), redirect_stdout(stdout), redirect_stderr(stderr):
            status = UPLOAD["main"]()
        self.assertEqual(status, expected, stderr.getvalue())
        return stdout.getvalue(), stderr.getvalue()

    def test_preview_and_replay(self):
        for profile in ("tencent", "aliyun", "cloudflare", "aws"):
            plan = json.loads(self.invoke("--dry-run", self.file, profile=profile)[0])
            self.assertIn(r"中文 \[a\]", plan["markdown"])
            self.assertIn("%20%5Ba%5D%28b%29", plan["url"])
        self.sdk.client.assert_not_called()
        args = ["--batch-id", plan["batch_id"], "--expect-plan", plan["plan_id"], self.file]
        self.assertEqual(self.invoke("--markdown", *args)[0].strip(), plan["markdown"])
        self.assertEqual(self.client.upload_fileobj.call_args.args[2], plan["key"])
        self.file.write_bytes(b"changed")
        self.invoke(*args, expected=2)
        self.client.upload_fileobj.assert_called_once()

    def test_sensitive_and_overwrite(self):
        self.file.write_bytes(b'{"token":"FAKE"}')
        preview = json.loads(self.invoke("--dry-run", self.file)[0])
        self.assertTrue(preview["sensitive"])
        self.assertEqual(preview["sensitive_reasons"], ["content"])
        env_file = self.file.with_name(".env")
        env_file.write_bytes(b"PLAIN=1")
        env_preview = json.loads(self.invoke("--dry-run", env_file)[0])
        self.assertTrue(env_preview["sensitive"])
        self.assertEqual(env_preview["sensitive_reasons"], ["filename"])
        self.invoke(self.file, expected=2)
        self.sdk.client.assert_not_called()
        self.file.write_bytes(b"clean")
        self.invoke("--key", "existing", self.file, expected=1)
        self.client.upload_fileobj.assert_not_called()
        self.invoke("--key", "existing", "--allow-overwrite", self.file)
        self.client.head_object.side_effect = ClientError("403")
        self.invoke("--key", "unknown", self.file, expected=1)
        self.client.head_object.side_effect = ClientError("404")
        self.invoke("--key", "new", self.file)
        self.assertEqual(self.client.upload_fileobj.call_count, 2)

    def test_delete(self):
        url = "https://s3-media.example.com/blog/old%20file.png"
        result = json.loads(self.invoke("delete", "--url", url, "--dry-run")[0])
        self.assertEqual(result["key"], "blog/old file.png")
        for invalid in (url + "?var=1", url.replace("s3-", "other-"), url + "/%2E%2E/key"):
            self.invoke("delete", "--url", invalid, expected=2)
        self.invoke("delete", "--key", "new", "--expect-plan", result["plan_id"], expected=2)
        self.sdk.client.assert_not_called()
        self.client.delete_object.return_value = {"DeleteMarker": True}
        output = self.invoke("delete", "--url", url, "--expect-plan", result["plan_id"])[0]
        self.assertTrue(json.loads(output)["delete_marker"])
        self.client.delete_object.assert_called_once_with(Bucket=result["bucket"], Key=result["key"])

    def test_partial_failure(self):
        other = self.file.with_name("second.txt")
        other.write_bytes(b"second")
        self.client.upload_fileobj.side_effect = [None, ClientError("Failed")]
        output, error = self.invoke(self.file, other, self.file, expected=1)
        self.assertEqual(json.loads(output)["status"], "uploaded")
        self.assertIn("second.txt", error)
        self.assertIn("Not attempted", error)
        self.assertEqual(self.client.upload_fileobj.call_count, 2)
