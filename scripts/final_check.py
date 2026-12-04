#!/usr/bin/env python3
"""Final submission gate for DianDa competition materials."""

from __future__ import annotations

import hashlib
import json
import re
import struct
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent
SUB = ROOT / "submission"
STATIC_ZIP = SUB / "dianda-static.zip"
SKILL_ZIP = SUB / "dianda-skill.zip"
COVER = SUB / "media" / "cover.png"
VIDEO = SUB / "media" / "dianda-demo.mp4"
PPT = SUB / "dianda-pitch.pptx"
REPORT = SUB / "acceptance-report.json"

# SHA-256 fingerprints keep the scanner useful without storing the raw values.
SENSITIVE_SHA256 = {
    "73b53846051d662cc393d7a751bd00c6a12ebf6ec2d2fd542b5ddfd442e2e123",
    "4f0e9f626de36f2b8d3aad97aba992decb13003f7af2698c3c469a84b8682b35",
}


def contains_sensitive(data: bytes) -> bool:
    """Scan exact fingerprints and common credential/phone shapes."""
    candidates = {data, data.strip(), data.rstrip(b"\r\n")}
    if any(hashlib.sha256(value).hexdigest() in SENSITIVE_SHA256 for value in candidates):
        return True
    text = data.decode("utf-8", errors="ignore")
    if re.search(r"(?<!\d)1[3-9]\d{9}(?!\d)", text):
        return True
    if re.search(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b", text):
        return True
    if re.search(r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----", text):
        return True
    return False


class Gate:
    def __init__(self) -> None:
        self.results: list[dict] = []

    def check(self, name: str, condition: bool, detail="") -> None:
        self.results.append({"name": name, "passed": bool(condition), "detail": detail})

    def run(self) -> int:
        self._archives()
        self._cover()
        self._video()
        self._ppt()
        self._acceptance()
        self._sensitive()
        self._hashes()
        passed = all(item["passed"] for item in self.results)
        output = {
            "passed": passed,
            "summary": {
                "total": len(self.results),
                "passed": sum(item["passed"] for item in self.results),
                "failed": sum(not item["passed"] for item in self.results),
            },
            "results": self.results,
        }
        (SUB / "final-check.json").write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0 if passed else 1

    def _archives(self) -> None:
        for path, limit in [(STATIC_ZIP, 50 * 1024 * 1024), (SKILL_ZIP, 2 * 1024 * 1024)]:
            self.check(f"{path.name}_exists", path.is_file())
            if not path.is_file():
                continue
            self.check(f"{path.name}_size", path.stat().st_size <= limit, path.stat().st_size)
            with zipfile.ZipFile(path) as archive:
                self.check(f"{path.name}_crc", archive.testzip() is None)
                names = archive.namelist()
                self.check(f"{path.name}_safe_paths", all(not n.startswith("/") and ".." not in Path(n).parts for n in names))
                if path == STATIC_ZIP:
                    package = json.loads(archive.read("package.json"))
                    html = archive.read("index.html").decode("utf-8")
                    refs = {n.removeprefix("./") for n in re.findall(r"(?:src|href)=\"(\./assets/[^\"]+)\"", html)}
                    assets = {n for n in names if n.startswith("assets/")}
                    self.check("static_package_metadata", bool(package.get("name") and package.get("version")))
                    self.check("static_assets_exact_match", refs == assets, {"referenced": sorted(refs), "actual": sorted(assets)})
                else:
                    text = archive.read("SKILL.md").decode("utf-8")
                    name = re.search(r"^name:\s*([a-z0-9]+(?:-[a-z0-9]+)*)\s*$", text, re.M)
                    self.check("skill_name_matches_zip", bool(name and name.group(1) == path.stem))

    def _cover(self) -> None:
        self.check("cover_exists", COVER.is_file())
        if not COVER.is_file():
            return
        data = COVER.read_bytes()
        self.check("cover_png", data[:8] == b"\x89PNG\r\n\x1a\n")
        width, height = struct.unpack(">II", data[16:24])
        self.check("cover_16_9", width * 9 == height * 16, [width, height])
        self.check("cover_under_5mb", len(data) <= 5 * 1024 * 1024, len(data))

    def _video(self) -> None:
        self.check("video_exists", VIDEO.is_file())
        if not VIDEO.is_file():
            return
        self.check("video_under_100mb", VIDEO.stat().st_size <= 100 * 1024 * 1024, VIDEO.stat().st_size)
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration,format_name:stream=codec_type,codec_name", "-of", "json", str(VIDEO)],
            capture_output=True, text=True, check=False,
        )
        self.check("video_probe", probe.returncode == 0, probe.stderr.strip())
        if probe.returncode == 0:
            info = json.loads(probe.stdout)
            duration = float(info.get("format", {}).get("duration", 0))
            codecs = {stream.get("codec_type"): stream.get("codec_name") for stream in info.get("streams", [])}
            self.check("video_duration_45_120s", 45 <= duration <= 120, duration)
            self.check("video_h264_aac", codecs.get("video") == "h264" and codecs.get("audio") == "aac", codecs)

    def _ppt(self) -> None:
        self.check("ppt_exists", PPT.is_file())
        if not PPT.is_file():
            return
        with zipfile.ZipFile(PPT) as archive:
            slides = [n for n in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
            text = "".join(
                "".join(node.text or "" for node in ElementTree.fromstring(archive.read(n)).iter() if node.tag.endswith("}t"))
                for n in slides
            )
        self.check("ppt_12_slides", len(slides) == 12, len(slides))
        required_groups = [
            ("94项后端测试", ("94项后端测试", "94后端")),
            ("26项在线验收", ("26项在线验收", "26核心在线")),
            ("13项升级验收", ("13项升级验收", "13升级在线")),
            ("168项静态断言", ("168项静态断言", "168静态断言")),
            ("等待短信审核", ("等待短信审核",)),
            ("公开静态演示已上线", ("静态演示已上线", "公开演示已上线")),
        ]
        for label, alternatives in required_groups:
            self.check(f"ppt_contains_{label}", any(value in text for value in alternatives))
        self.check("ppt_no_old_counts", "36项后端测试" not in text and "16项在线验收" not in text)
        self.check("ppt_no_unverified_ten_minutes", "10分钟建立" not in text and "一句话：10分钟" not in text)

    def _acceptance(self) -> None:
        self.check("acceptance_exists", REPORT.is_file())
        if not REPORT.is_file():
            return
        report = json.loads(REPORT.read_text(encoding="utf-8"))
        self.check("acceptance_passed", report.get("passed") is True, report.get("summary"))
        self.check("acceptance_26_checks", report.get("summary", {}).get("total") >= 26 and report.get("summary", {}).get("failed") == 0)

        upgrade = SUB / "upgrade-acceptance.json"
        self.check("upgrade_acceptance_exists", upgrade.is_file())
        if upgrade.is_file():
            data = json.loads(upgrade.read_text(encoding="utf-8"))
            self.check("upgrade_acceptance_passed", data.get("passed") is True, data.get("summary"))

        benchmark = SUB / "ai-necessity-benchmark.json"
        self.check("ai_benchmark_exists", benchmark.is_file())
        if benchmark.is_file():
            data = json.loads(benchmark.read_text(encoding="utf-8"))
            self.check("ai_benchmark_honest_mode", data.get("is_real_model_benchmark") is False)
            self.check("ai_benchmark_30_cases", data.get("sample_size") == 30)

        user_summary = ROOT / "docs" / "user-study-summary.json"
        self.check("user_study_summary_exists", user_summary.is_file())
        if user_summary.is_file():
            data = json.loads(user_summary.read_text(encoding="utf-8"))
            self.check("user_study_no_fabrication", data.get("participants") == len(json.loads((ROOT / "docs" / "user-study-records.json").read_text(encoding="utf-8"))))

    def _sensitive(self) -> None:
        targets = [STATIC_ZIP, SKILL_ZIP, PPT, COVER, REPORT, SUB / "作品提交说明.md", SUB / "官网表单填写.md"]
        found = []
        for path in targets:
            if not path.is_file():
                continue
            data = path.read_bytes()
            if contains_sensitive(data):
                found.append([path.name, "sensitive-pattern-or-fingerprint"])
            if zipfile.is_zipfile(path):
                with zipfile.ZipFile(path) as archive:
                    for name in archive.namelist():
                        if contains_sensitive(archive.read(name)):
                            found.append([f"{path.name}:{name}", "sensitive-pattern-or-fingerprint"])
        self.check("no_phone_or_local_admin_token", not found, found)

    def _hashes(self) -> None:
        sums = SUB / "SHA256SUMS.txt"
        self.check("sha256_file_exists", sums.is_file())
        if not sums.is_file():
            return
        lines = sums.read_text(encoding="utf-8").splitlines()
        expected = {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in lines if "  " in line}
        for path in [STATIC_ZIP, SKILL_ZIP]:
            key = f"submission/{path.name}"
            actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
            self.check(f"sha256_{path.name}", expected.get(key) == actual, {"expected": expected.get(key), "actual": actual})


if __name__ == "__main__":
    sys.exit(Gate().run())
