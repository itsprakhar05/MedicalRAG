import re
from dataclasses import dataclass

@dataclass
class Clause:
    breadcrumb: str
    text: str
    children: list[str]

HEADING = re.compile(r'^(#{1,6})\s+(.+?)\s*$')
PAGE = re.compile(r'<!-- page (\d+) -->')

def count(text):
    return len(re.findall(r'\w+|[^\w\s]', text, flags=re.UNICODE))

def blocks(markdown):
    lines = markdown.splitlines()
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if HEADING.match(line) or PAGE.search(line):
            out.append(line)
            i += 1
            continue
        table = '|' in line and i + 1 < len(lines) and re.match(r'^\s*\|?\s*:?-{3,}', lines[i+1])
        if table:
            rows = [line, lines[i+1]]
            i += 2
            while i < len(lines) and lines[i].strip() and '|' in lines[i]:
                rows.append(lines[i]); i += 1
            out.append('\n'.join(rows))
            continue
        para = [line]; i += 1
        while i < len(lines) and lines[i].strip() and not HEADING.match(lines[i]) and not PAGE.search(lines[i]) and not ('|' in lines[i] and i + 1 < len(lines) and re.match(r'^\s*\|?\s*:?-{3,}', lines[i+1])):
            para.append(lines[i]); i += 1
        text = '\n'.join(para)
        # Split unusually long paragraphs at sentence/word boundaries.
        words = text.split()
        if count(text) > 300:
            for start in range(0, len(words), 180): out.append(' '.join(words[start:start+180]))
        else: out.append(text)
    return out

def chunk_markdown(markdown):
    sections = []
    stack = []
    current = []
    breadcrumb = 'Document'
    def flush():
        nonlocal current
        if current:
            sections.append((breadcrumb, current)); current = []
    for block in blocks(markdown):
        h = HEADING.match(block)
        if h:
            flush()
            level = len(h.group(1))
            stack[:] = stack[:level-1]
            stack.append(h.group(2))
            breadcrumb = ' > '.join(stack)
        else: current.append(block)
    flush()
    result = []
    for crumb, units in sections:
        groups, group, n = [], [], 0
        for unit in units:
            size = count(unit)
            if group and n + size > 1500:
                groups.append(group); group=[]; n=0
            group.append(unit); n += size
        if group: groups.append(group)
        for group in groups:
            children, batch, n = [], [], 0
            child_units = []
            for unit in group:
                rows = unit.splitlines()
                if len(rows) >= 2 and '|' in rows[0] and re.match(r'^\s*\|?\s*:?-{3,}', rows[1]):
                    head = rows[:2]
                    part = head.copy()
                    for row in rows[2:]:
                        if len(part) > 2 and count('\n'.join(part + [row])) + count(crumb) > 400:
                            child_units.append('\n'.join(part))
                            part = head.copy()
                        part.append(row)
                    child_units.append('\n'.join(part))
                else:
                    child_units.append(unit)
            for unit in child_units:
                size=count(unit) + count(crumb)
                if batch and n + size > 400:
                    children.append(crumb + '\n\n' + '\n\n'.join(batch)); batch=[]; n=0
                batch.append(unit); n += size
            if batch: children.append(crumb + '\n\n' + '\n\n'.join(batch))
            result.append(Clause(crumb, '\n\n'.join(group), children))
    return result
