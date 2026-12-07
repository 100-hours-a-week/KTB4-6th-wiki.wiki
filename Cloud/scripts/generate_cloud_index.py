#!/usr/bin/env python3
"""
generate_cloud_index.py

팀 Wiki 로컬 클론의 Cloud/{N}단계/ 문서를 스캔해서 다음 두 곳의 Cloud 목록을 생성한다.

- _Sidebar.md: "### CLOUD" 제목 다음 줄부터 다음 "##"/"###" 제목 전까지만 다시 쓴다.
  Cloud-Wiki 링크를 맨 위에 두고 단계별 대표 문서를 나열하며,
  상세 문서는 단계마다 <details>로 접어서 표시한다.
- Cloud/Cloud-Wiki.md: <!-- AUTO:START --> ~ <!-- AUTO:END --> 구간만 다시 쓴다.
  단계별 대표 문서와 상세 문서를 모두 펼쳐서 표시한다.

이 팀 Wiki는 다른 팀원도 함께 쓰므로, 위 두 구간 밖의 내용과 Home.md, _Footer.md 등
다른 파일은 읽거나 쓰지 않는다. git add/commit/push도 하지 않는다.

규칙:
  - 단계 폴더: Cloud/ 바로 아래의 "{숫자}단계" 폴더. 숫자 순으로 정렬한다.
  - 대표 문서: 단계 폴더 안에서 파일명이 "{숫자}단계"로 시작하는 .md 파일.
  - 상세 문서: 그 외의 .md 파일. 파일명 앞의 순서 번호("1. ", "1.1. ")로 정렬하고,
    번호가 없는 파일은 경고와 함께 맨 뒤에 파일명 순으로 둔다.
  - 링크 대상(페이지 이름)은 파일명에서 .md를 빼고 공백을 "-"로 바꾼 값이다. GitHub Wiki는
    폴더와 관계없이 페이지 이름으로 문서를 찾고, 게시 주소에서 공백을 "-"로 바꾼다.
  - 보이는 이름은 파일명의 "-"를 공백으로 바꿔 만든다. GitHub Wiki가 제목의 " + "를
    "---"로 저장하므로 "---"는 " + "로 되돌리고, 하이픈으로 저장된 "‐"(U+2010)는 "-"로 보인다.

사용법 (팀 Wiki 클론 폴더 안에서):
  python3 Cloud/scripts/generate_cloud_index.py           # 생성
  python3 Cloud/scripts/generate_cloud_index.py --check   # 바뀔 내용만 출력, 쓰지 않음
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
import unicodedata
from pathlib import Path

SIDEBAR_HEADING = "### CLOUD"
AUTO_START = "<!-- AUTO:START -->"
AUTO_END = "<!-- AUTO:END -->"
# 자동 구간을 웹에서 직접 고치면 다음 실행 때 덮어써지므로 안내 주석을 함께 넣는다.
AUTO_NOTICE = "<!-- 이 구간은 Cloud/scripts/generate_cloud_index.py가 생성한다. 직접 수정하지 말 것 -->"

STAGE_DIR_RE = re.compile(r"^(\d+)단계$")
ORDER_RE = re.compile(r"^(\d+(?:\.\d+)*)\.\s")


def nfc(text: str) -> str:
    # macOS 파일 시스템에서 읽은 한글 이름이 NFD일 수 있어 링크 문자열은 NFC로 통일한다.
    return unicodedata.normalize("NFC", text)


def display_name(stem: str) -> str:
    return stem.replace("---", " + ").replace("-", " ").replace("‐", "-")


def link(label: str, stem: str) -> str:
    return f"[[{label}|{stem.replace(' ', '-')}]]"


def order_key(stem: str) -> tuple:
    # "1.1. 제목"은 (0, (1, 1), ...)이 되어 "1. "과 "2. " 사이에 온다. 문자열 정렬이면 "10."이 "2."보다 앞선다.
    m = ORDER_RE.match(stem)
    if not m:
        return (1, (), stem)
    return (0, tuple(int(n) for n in m.group(1).split(".")), stem)


def scan_stages(cloud_dir: Path) -> list[dict]:
    stages = []
    for d in cloud_dir.iterdir():
        m = STAGE_DIR_RE.match(nfc(d.name))
        if not d.is_dir() or not m:
            continue
        num = int(m.group(1))
        prefix = f"{num}단계"
        reps, details = [], []
        for f in d.iterdir():
            if not f.is_file() or f.suffix != ".md":
                continue
            stem = nfc(f.stem)
            (reps if stem.startswith(prefix) else details).append(stem)
        if len(reps) != 1:
            # 대표 문서가 없거나 둘 이상이면 어느 것을 대표로 쓸지 판단할 수 없으므로 멈춘다.
            sys.exit(f"[실패] {d.name}: 대표 문서('{prefix}'로 시작하는 .md)가 {len(reps)}개입니다.")
        for stem in details:
            if not ORDER_RE.match(stem):
                print(f"[경고] {d.name}/{stem}.md: 순서 번호가 없어 맨 뒤에 둡니다.", file=sys.stderr)
        stages.append({"num": num, "rep": reps[0], "details": sorted(details, key=order_key)})
    if not stages:
        sys.exit(f"[실패] {cloud_dir}에서 '{{숫자}}단계' 폴더를 찾지 못했습니다.")
    return sorted(stages, key=lambda s: s["num"])


def rep_label(stage: dict) -> str:
    # 기존 사이드바 표기("1. EC2 + Docker ...")를 따른다: "1단계. 제목" → "1. 제목"
    title = display_name(stage["rep"])
    return re.sub(rf"^{stage['num']}단계\.\s*", f"{stage['num']}. ", title)


def build_sidebar_block(stages: list[dict]) -> list[str]:
    # 상세 문서 접기는 대표 문서 항목 아래에 두 칸 들여써서 같은 목록 항목 안에 넣는다.
    # <summary> 뒤와 </details> 앞의 빈 줄은 지우면 안 된다. 빈 줄이 없으면 그 사이의
    # "- [[...]]"가 HTML 블록의 일부로 처리되어 목록과 링크로 렌더링되지 않는다.
    indent = "  "
    # 클라우드 전체 목차로 이동하는 링크를 단계별 문서보다 먼저 표시한다.
    lines = ["", f"- {link('Cloud Wiki', 'Cloud-Wiki')}", ""]
    for s in stages:
        lines.append(f"- {link(rep_label(s), s['rep'])}")
        if s["details"]:
            lines += [f"{indent}<details>", f"{indent}<summary>{s['num']}단계 상세 문서</summary>", ""]
            lines += [f"{indent}- {link(display_name(d), d)}" for d in s["details"]]
            lines += ["", f"{indent}</details>"]
        lines.append("")
    return lines


def build_cloud_wiki_block(stages: list[dict]) -> list[str]:
    lines = [AUTO_NOTICE, ""]
    for s in stages:
        lines.append(f"### {s['num']}단계")
        lines.append("")
        lines.append(f"- {link(display_name(s['rep']), s['rep'])}")
        lines += [f"  - {link(display_name(d), d)}" for d in s["details"]]
        lines.append("")
    return lines


def replace_sidebar(text: str, block: list[str]) -> str:
    lines = text.split("\n")
    idx = [i for i, l in enumerate(lines) if l.rstrip() == SIDEBAR_HEADING]
    if len(idx) != 1:
        sys.exit(f"[실패] _Sidebar.md에서 '{SIDEBAR_HEADING}' 제목이 {len(idx)}개입니다. 수정하지 않습니다.")
    start = idx[0] + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith(("## ", "### "))), None)
    if end is None:
        # 다음 제목이 없으면 CLOUD 구간의 끝을 판단할 수 없어 다른 팀 메뉴를 덮어쓸 위험이 있다.
        sys.exit(f"[실패] _Sidebar.md에서 '{SIDEBAR_HEADING}' 다음 제목을 찾지 못했습니다. 수정하지 않습니다.")
    return "\n".join(lines[:start] + block + lines[end:])


def replace_auto(text: str, block: list[str], name: str) -> str:
    if text.count(AUTO_START) != 1 or text.count(AUTO_END) != 1:
        sys.exit(f"[실패] {name}에 '{AUTO_START}'와 '{AUTO_END}'가 각각 하나씩 있어야 합니다.")
    head, rest = text.split(AUTO_START)
    _, tail = rest.split(AUTO_END)
    return head + AUTO_START + "\n" + "\n".join(block) + AUTO_END + tail


def main() -> int:
    parser = argparse.ArgumentParser(description="팀 Wiki Cloud 목록 생성")
    parser.add_argument("--check", action="store_true", help="바뀔 내용만 출력하고 쓰지 않음")
    parser.add_argument("--wiki-root", type=Path, default=Path(__file__).resolve().parents[2],
                        help="팀 Wiki 클론 경로 (기본값: 이 스크립트 기준 상위 두 단계)")
    args = parser.parse_args()

    root = args.wiki_root
    stages = scan_stages(root / "Cloud")
    targets = [
        (root / "_Sidebar.md", lambda t: replace_sidebar(t, build_sidebar_block(stages))),
        (root / "Cloud" / "Cloud-Wiki.md", lambda t: replace_auto(t, build_cloud_wiki_block(stages), "Cloud-Wiki.md")),
    ]

    changed = False
    for path, render in targets:
        # newline=""로 읽고 써서 기존 줄바꿈 형식과 파일 끝 상태를 그대로 유지한다.
        old = path.read_text(encoding="utf-8", newline="")
        new = render(old)
        if new == old:
            print(f"[동일] {path.relative_to(root)}")
            continue
        changed = True
        if args.check:
            sys.stdout.writelines(difflib.unified_diff(
                old.splitlines(keepends=True), new.splitlines(keepends=True),
                fromfile=f"a/{path.relative_to(root)}", tofile=f"b/{path.relative_to(root)}"))
            print()
        else:
            path.write_text(new, encoding="utf-8", newline="")
            print(f"[갱신] {path.relative_to(root)}")

    # --check에서 차이가 있으면 1을 반환해 CI 등에서 갱신 누락을 잡을 수 있게 한다.
    return 1 if (args.check and changed) else 0


if __name__ == "__main__":
    sys.exit(main())
