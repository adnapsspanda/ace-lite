from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

GITATTRIBUTES_REL = ".gitattributes"
MANIFEST_REL = "artifacts/p1_recall_plan/freeze_4e80ac2/MANIFEST.sha256"

# Hash-pinned anchors: MANIFEST.sha256 records the byte values of freeze commit 4e80ac2.
# On baseline aadf719, later feature commits (d861d56 / 0af38e3) legitimately modified
# pyproject.toml (adding mypy version/typecheck config after the freeze), so the old
# 4e80ac2 value 7774b82e77691e1cfa9d728a7c77ce70dc0459b30ceeb9bffcfd8dc880501d6b
# no longer covers current pyproject.toml. Per owner decision: MANIFEST is untouched and
# no new freeze commit is made; pyproject.toml is anchored to its current CRLF hash on
# baseline aadf719, while the other two exempt files use the present MANIFEST value.
# Any exempt file converted to LF or deviating from its anchor fails check C.
ANCHOR_OVERRIDES = {
    "pyproject.toml": "3f04f0acd8a124591d759292ac374dfcc3346d3ec2483969c33f3be4020b3d22",
}

REBUILD_HINT = "重建 MANIFEST 并出新的冻结提交"

# Failure suffix for check C; tests/CI grep for this literal hint.
C_FAILURE_SUFFIX = f"若确需改变{chr(65292)}必须{REBUILD_HINT}"


def _load_exempt_paths(root: Path) -> list[str]:
    """Exemption source of truth: per-file `-text` lines in .gitattributes."""
    attrs = root / GITATTRIBUTES_REL
    if not attrs.exists():
        return []
    exempt: list[str] = []
    for raw in attrs.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        pattern, flags = parts[0], parts[1:]
        if "-text" in flags and not pattern.endswith("/"):
            exempt.append(pattern.lstrip("/"))
    return exempt


def _load_manifest_hashes(root: Path) -> dict[str, str]:
    manifest = root / MANIFEST_REL
    hashes: dict[str, str] = {}
    if not manifest.exists():
        return hashes
    for raw in manifest.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        digest, rel = parts[0], parts[1].strip().lstrip("*").strip()
        hashes[rel] = digest
    return hashes


def _iter_tracked_files(root: Path) -> list[Path]:
    if (root / ".git").exists():
        try:
            output = subprocess.run(
                ["git", "-C", str(root), "ls-files", "-z"],
                capture_output=True,
                check=True,
            ).stdout
            rels = [
                item.decode("utf-8", errors="surrogateescape")
                for item in output.split(b"\0")
                if item
            ]
            return [root / rel for rel in rels if (root / rel).is_file()]
        except Exception:
            pass
    result: list[Path] = []
    for path in root.rglob("*"):
        if ".git" in path.parts:
            continue
        if path.is_file():
            result.append(path)
    return result


def _classify(data: bytes) -> tuple[bool, int, int, bool]:
    """Return (is_binary, crlf_lines, bare_lf_lines, has_bare_cr)."""
    if b"\0" in data:
        return True, 0, 0, False
    crlf = data.count(b"\r\n")
    bare_lf = data.count(b"\n") - crlf
    bare_cr = data.count(b"\r") - crlf
    return False, crlf, bare_lf, bare_cr > 0


def run_checks(root: Path) -> tuple[int, list[str]]:
    lines: list[str] = []
    failed = False
    root = root.resolve()

    exempt = _load_exempt_paths(root)
    exempt_set = set(exempt)
    manifest_hashes = _load_manifest_hashes(root)

    text_files: list[tuple[str, bytes]] = []
    for path in _iter_tracked_files(root):
        try:
            data = path.read_bytes()
        except OSError:
            continue
        is_binary, _, _, _ = _classify(data)
        if is_binary:
            continue
        rel = path.relative_to(root).as_posix()
        text_files.append((rel, data))

    # A: any text file mixing CRLF and bare LF fails.
    a_problems: list[str] = []
    for rel, data in text_files:
        _, crlf, bare_lf, _ = _classify(data)
        if crlf > 0 and bare_lf > 0:
            a_problems.append(f"  {rel}: mixed line endings (crlf={crlf}, lf={bare_lf})")
    if a_problems:
        failed = True
        lines.append("FAIL A: mixed line endings in new/modified files")
        lines.extend(a_problems)
    else:
        lines.append("PASS A: no mixed-line-ending text files")

    # B: CRLF on non-exempt paths fails (freeze_*/** also requires LF).
    b_problems: list[str] = []
    for rel, data in text_files:
        if rel in exempt_set:
            continue
        _, crlf, _, _ = _classify(data)
        if crlf > 0:
            b_problems.append(f"  {rel}: CRLF lines={crlf}")
    if b_problems:
        failed = True
        lines.append("FAIL B: CRLF on non-exempt paths")
        lines.extend(b_problems)
    else:
        lines.append("PASS B: non-exempt paths are LF")

    # C: exempt files must be pure CRLF with sha256 equal to the pinned anchor.
    c_problems: list[str] = []
    if not exempt:
        c_problems.append(f"  {GITATTRIBUTES_REL}: no -text exemption lines found")
    for rel in exempt:
        path = root / rel
        if not path.is_file():
            c_problems.append(f"  {rel}: exempt file missing")
            continue
        data = path.read_bytes()
        _, crlf, bare_lf, has_bare_cr = _classify(data)
        if crlf == 0 or bare_lf > 0 or has_bare_cr:
            c_problems.append(
                f"  {rel}: exempt file must be pure CRLF (crlf={crlf}, lf={bare_lf}, bare_cr={has_bare_cr})"
            )
        expected = ANCHOR_OVERRIDES.get(rel) or manifest_hashes.get(rel)
        if expected is None:
            c_problems.append(f"  {rel}: path not present in MANIFEST.sha256")
            continue
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected:
            c_problems.append(
                f"  {rel}: sha256 drift actual={actual} expected={expected}"
            )
    if c_problems:
        failed = True
        lines.append("FAIL C: exempt file lock violated")
        lines.extend(c_problems)
        lines.append(f"  {C_FAILURE_SUFFIX}")
    else:
        lines.append("PASS C: exempt files pure CRLF and sha256 equal to anchor")
        for rel in exempt:
            anchor = "baseline-override" if rel in ANCHOR_OVERRIDES else "MANIFEST"
            lines.append(
                f"  {rel}: sha256={ANCHOR_OVERRIDES.get(rel) or manifest_hashes.get(rel)} ({anchor})"
            )

    # D: freeze_*/** follows ordinary path rules (LF), with no directory-level exemption.
    d_problems: list[str] = []
    dir_exempt = [
        rel
        for rel in exempt
        if rel.endswith("/*") or rel.endswith("/**") or ("/" not in rel and "*" in rel)
    ]
    if dir_exempt:
        d_problems.append(f"  .gitattributes contains directory/glob exemption: {dir_exempt}")
    freeze_files = [
        (rel, data)
        for rel, data in text_files
        if any(part.startswith("freeze_") for part in rel.split("/")[:-1])
    ]
    for rel, data in freeze_files:
        _, crlf, bare_lf, has_bare_cr = _classify(data)
        if crlf > 0 or has_bare_cr:
            d_problems.append(
                f"  {rel}: freeze package text must be LF (crlf={crlf}, lf={bare_lf})"
            )
        if rel in exempt_set:
            d_problems.append(f"  {rel}: freeze package file must not be -text exempt")
    if d_problems:
        failed = True
        lines.append("FAIL D: freeze_*/** line-ending violation")
        lines.extend(d_problems)
    else:
        lines.append(f"PASS D: freeze_*/** requires LF ({len(freeze_files)} files checked)")

    return (1 if failed else 0), lines


def main() -> int:
    parser = argparse.ArgumentParser(description="Check repository line-ending policy.")
    parser.add_argument("--root", default=".", help="Repository root path.")
    args = parser.parse_args()
    code, output = run_checks(Path(args.root))
    print("\n".join(output))
    return code


if __name__ == "__main__":
    sys.exit(main())
