"""One page for both protagonists, for clients that search the readings.

Two nearly identical pages fill the first results twice and push the original scenes out.
Wording that only one route has keeps its own line and says so.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

_WORDS = re.compile(r"哲|铃|哥哥|妹妹|兄长|他|她")
_PAGE = re.compile(r"(.+)-([FM])\.md")
_TITLE = re.compile(r" · [铃哲]视角$")
_LEAD = re.compile(r"((?:> )*(?:- )?)(.*)", re.S)
_SPEAKER = re.compile(r"(?:> )*\*\*[铃哲]\*\*　")
_NOTE = "*铃、哲两个视角合成一篇：按铃为主角书写，选哲时两人的对白和称呼互换。标了视角的行只在该视角出现。*"


def _paragraphs(text: str) -> list[str]:
    return [_TITLE.sub("", p.strip("\n")) if p.lstrip("\n").startswith("#") else p.strip("\n")
            for p in re.split(r"\n\s*\n", text) if p.strip()]


def _mark(paragraph: str, side: str) -> str:
    if paragraph.startswith("#"):
        return f"{paragraph}（仅{side}视角）"
    lead, body = _LEAD.fullmatch(paragraph).groups()
    return f"{lead}（{side}视角）{body}"


def merge_sides(first: str, second: str) -> str:
    """Join the pages of 铃 and 哲. Lines that differ only in who of the two speaks are printed once."""
    pages = [_paragraphs(t) for t in (first, second)]
    keys = [[_WORDS.sub("", p) for p in page] for page in pages]
    result = []
    for kind, a, b, c, d in SequenceMatcher(None, *keys, autojunk=False).get_opcodes():
        if kind == "equal":
            for left, right in zip(pages[0][a:b], pages[1][c:d], strict=True):
                # Spoken by the same sibling in both routes, so the general note does not apply.
                same = left == right and _SPEAKER.match(left)
                result.append(left.replace("**　", "（两个视角都是同一人）**　", 1) if same else left)
                if left.startswith("## "):
                    result.append(_NOTE)
            continue
        # Alternate the versions so that a reply stays next to its counterpart.
        left, right = pages[0][a:b], pages[1][c:d]
        paired = len(left) == len(right)
        for number in range(max(len(left), len(right))):
            result.extend(_mark(p[number], s) for p, s in ((left, "铃"), (right, "哲")) if paired and number < len(p))
        if not paired:
            result.extend([*(_mark(p, "铃") for p in left), *(_mark(p, "哲") for p in right)])
    return "\n\n".join(result) + "\n"


def search_pages(pages: dict[str, str]) -> dict[str, str]:
    """Merge the pairs. Dialogue without a known place stays out, as the corpus already has it in its own scenes."""
    result, pairs = {}, {}
    for name, text in pages.items():
        match = _PAGE.fullmatch(name)
        if match and f"{match[1]}-{'M' if match[2] == 'F' else 'F'}.md" in pages:
            pairs.setdefault(match[1], {})[match[2]] = text
        else:
            result[name] = text
    for name, sides in pairs.items():
        if not name.endswith("-other"):
            result[f"{name}.md"] = merge_sides(sides["F"], sides["M"])
    return result
