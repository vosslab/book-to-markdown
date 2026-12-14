#!/usr/bin/env python3
"""Check the standalone PDF region inspector through its public command line."""

import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile

import pymupdf


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "tools" / "pdf_region_text.py"


def run_inspector(source: pathlib.Path, stage: pathlib.Path, *options: str) -> subprocess.CompletedProcess:
	"""Run the tool with the given source, stage, and remaining CLI options."""
	command = [sys.executable, str(SCRIPT), "--source", str(source), "--stage", str(stage), *options]
	return subprocess.run(command, capture_output=True, text=True, check=False)


def require(condition: bool, message: str) -> None:
	"""Raise an actionable error when a workflow check fails."""
	if not condition:
		raise RuntimeError(message)


def main() -> None:
	"""Exercise extraction, source integrity, and output/path validation."""
	temp_root = pathlib.Path(tempfile.gettempdir()).resolve()
	with tempfile.TemporaryDirectory(dir=temp_root) as temp_name:
		root = pathlib.Path(temp_name)
		stage = root / "stage"
		stage.mkdir()
		source = root / "source.pdf"
		document = pymupdf.open()
		page = document.new_page(width=320, height=420)
		page.insert_text((30, 55), "Wrapped source", fontsize=12)
		page.insert_text((30, 75), "words stay ordered", fontsize=12)
		page.set_cropbox(pymupdf.Rect(20, 20, 280, 380))
		page.set_rotation(90)
		document.save(source)
		document.close()
		original = source.read_bytes()
		options = ("--page", "1", "--rectangle", "0", "0", "180", "100", "--output", "report.json")
		result = run_inspector(source, stage, *options)
		require(result.returncode == 0, f"region extraction failed: {result.stderr}")
		report_path = stage / "report.json"
		original_report = report_path.read_bytes()
		report = json.loads(original_report)
		words = [word["text"] for word in report["included_words"]]
		require(words == ["Wrapped", "source", "words", "stay", "ordered"], f"unexpected words: {words}")
		require(report["source_sha256"] == hashlib.sha256(original).hexdigest(), "source hash changed")
		require(report["original_geometry"]["rotation_degrees"] == 90, "rotation was not preserved")
		require(report["original_geometry"]["cropbox"] == [20.0, 20.0, 280.0, 380.0], "crop box changed")
		require(source.read_bytes() == original, "source PDF was modified")
		document = pymupdf.open(stream=original, filetype="pdf")
		page = document[0]
		page.set_rotation(0)
		page.set_cropbox(page.mediabox)
		word = page.get_text("words", sort=False)[0]
		rectangle = [word[0], word[1], (word[0] + word[2]) / 2, word[3]]
		document.close()
		crossing = ("--page", "1", "--rectangle", *(str(value) for value in rectangle), "--output", "crossing.json")
		result = run_inspector(source, stage, *crossing)
		require(result.returncode == 0, f"boundary extraction failed: {result.stderr}")
		crossing_report = json.loads((stage / "crossing.json").read_bytes())
		require(crossing_report["included_words"] == [], "crossing word was included")
		crossing_words = [word["text"] for word in crossing_report["crossing_words"]]
		require(crossing_words == ["Wrapped"], f"crossing word was not reported: {crossing_words}")
		result = run_inspector(source, stage, *options)
		require(result.returncode != 0, "existing output was accepted")
		require(report_path.read_bytes() == original_report, "existing output was overwritten")
		bad_page = ("--page", "2", "--rectangle", "0", "0", "10", "10", "--output", "invalid.json")
		result = run_inspector(source, stage, *bad_page)
		require(result.returncode != 0 and not (stage / "invalid.json").exists(), "invalid page was accepted")
		bad_rectangle = ("--page", "1", "--rectangle", "0", "0", "400", "10", "--output", "invalid.json")
		result = run_inspector(source, stage, *bad_rectangle)
		require(result.returncode != 0 and not (stage / "invalid.json").exists(), "invalid rectangle was accepted")
		linked_source = root / "linked.pdf"
		linked_source.symlink_to(source)
		result = run_inspector(linked_source, stage, *bad_page)
		require(result.returncode != 0 and "symlink" in result.stderr, "linked source was accepted")
		linked_stage = root / "linked-stage"
		linked_stage.symlink_to(stage, target_is_directory=True)
		result = run_inspector(source, linked_stage, *options)
		require(result.returncode != 0 and "symlink" in result.stderr, "linked stage was accepted")
		traversal = ("--page", "1", "--rectangle", "0", "0", "10", "10", "--output", "../escape.json")
		result = run_inspector(source, stage, *traversal)
		require(result.returncode != 0 and not (root / "escape.json").exists(), "output traversal was accepted")
		(stage / "dangling.json").symlink_to(stage / "missing.json")
		dangling = ("--page", "1", "--rectangle", "0", "0", "10", "10", "--output", "dangling.json")
		result = run_inspector(source, stage, *dangling)
		require(result.returncode != 0 and (stage / "dangling.json").is_symlink(), "dangling link was replaced")
	print("PDF region inspector end-to-end checks passed")


if __name__ == "__main__":
	main()
