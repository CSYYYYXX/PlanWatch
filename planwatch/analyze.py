"""Aggregate only what we can observe. No scoring model and no network calls."""
import re
from collections import Counter, defaultdict
from datetime import timedelta

# Deliberately avoid matching a generic bug description or an ordinary "continue".
CORRECTION = re.compile(
    r"还是(?:不对|错了|没(?:有)?(?:解决|修好|生效)|报错|跑不通)|又(?:错了|报错了|改错了)|"
    r"(?:你|这[个里]?)(?:理解|弄|搞|算|写|改|看)?错了|(?:你)?理解反了|"
    r"你(?:根本|并|怎么|又)?没(?:有)?(?:按|跑|看|读|理解|改|做|测试|验证)|"
    r"我(?:刚刚?|已经|之前)?(?:不是说过|说的是)|不是(?:让你|这个意思|我要的)|"
    r"^(?:不对|错了|搞错了)(?:[，。！,!\s]|$)|"
    r"\b(?:still (?:doesn['’]t work|fails?|broken|wrong|not (?:working|fixed))|"
    r"you (?:missed|ignored|forgot|misunderstood|broke|didn['’]t (?:run|read|test|fix))|"
    r"that['’]s (?:wrong|not what i (?:asked|meant))|same error again)\b", re.I,
)

# numerator, denominator, label, unit, definition
METRICS = [
    ('corrections', 'replies', '疑似纠正率', '%', '同一会话中，答复后 60 分钟内的追问里，有多少包含“还是不对”等中英文纠正措辞。去掉代码块和引用行后检查前 240 个字符。'),
    ('tool_errors', 'tool_turns', '工具报错轮占比', '%', '调用过工具的轮次中，至少有一次可识别工具错误的比例。'),
    ('tools', 'tool_turns', '每轮工具调用', '次', '工具调用总数除以使用过工具的轮数。多步任务通常需要更多调用。'),
    ('replies', 'answered', '短时追问率', '%', '有答复的轮次中，60 分钟内又收到用户输入的比例。正常追加需求也计入。'),
]
DAY = timedelta(days=1)


def corrected(text):
    # Quoted code/logs can contain previous conversations and error messages.
    clean = re.sub(r'\x60\x60\x60.*?(?:\x60\x60\x60|$)', '', text, flags=re.S)
    clean = '\n'.join(s for s in clean.splitlines() if not s.lstrip().startswith('>'))
    return bool(CORRECTION.search(clean.strip()[:240]))


def collect(sources, tz, until=None, cases=None):
    """Attribute a follow-up to the preceding answer, including across midnight."""
    groups = defaultdict(lambda: defaultdict(Counter))
    for client, turns in sources:
        last = {}
        for turn in turns:
            day = turn.at.astimezone(tz).date()
            if until and day > until:
                continue
            previous = last.pop(turn.session, None)
            if previous:
                end, bucket, original = previous
                if timedelta() <= turn.at - end <= timedelta(hours=1):
                    bucket['replies'] += 1
                    if corrected(turn.prompt):
                        bucket['corrections'] += 1
                        if cases is not None:
                            key = client, original.model, original.effort
                            cases.setdefault(key, []).append(dict(
                                date=str(original.at.astimezone(tz).date()), prompt=original.prompt,
                                answer=original.answer, reply=turn.prompt))
            key = client, turn.model, turn.effort
            counts = groups[key][day]
            counts.update(turns=1, answered=int(turn.answered), tools=turn.tools,
                          tool_turns=int(turn.tools > 0), tool_errors=int(turn.errors > 0))
            if turn.answered:
                last[turn.session] = (turn.end or turn.at, counts, turn if cases is not None else None)
    return groups


def pairs(counts):
    return [[counts[num], counts[den]] for num, den, *_ in METRICS]


def summarize(days, dates):
    total = Counter()
    active = 0
    for day in dates:
        counts = days.get(day)
        if counts:
            active += 1
            total.update(counts)
    return dict(start=str(dates[0]) if dates else '', end=str(dates[-1]) if dates else '',
                turns=total['turns'], active=active, metrics=pairs(total))


def window(days, end, n=None):
    if n is None:
        dates = sorted(days)
        mid = len(dates) // 2
        step = (len(dates) + 59) // 60
    else:
        dates = [end - i*DAY for i in reversed(range(n*2))]
        mid, step = n, (1 if n <= 30 else 5)
    before, now = dates[:mid], dates[mid:]
    # Bin each half separately. Preserve the denominators, never average percentages.
    def bins(side):
        return [summarize(days, side[i:i+step]) for i in range(0, len(side), step)]
    left, right = bins(before), bins(now)
    return dict(before=summarize(days, before), now=summarize(days, now),
                step=step, split=len(left), points=left+right)


def build(groups, until=None, cases=None):
    result = []
    for (client, model, effort), days in groups.items():
        end = until or max(days)
        windows = {str(n): window(days, end, n) for n in (7, 14, 30, 90)}
        windows['active'] = window(days, end)
        result.append(dict(client=client, model=model, effort=effort, first=str(min(days)),
                           last=str(max(days)), turns=sum(v['turns'] for v in days.values()),
                           periods=windows))
        if cases is not None:
            items = cases.get((client, model, effort), [])
            result[-1]['cases'] = sorted(items, key=lambda x: x['date'], reverse=True)
    if not result:
        raise ValueError('没有找到用户轮次，请检查日志格式、路径与截止日期。')
    return sorted(result, key=lambda g: (-g['turns'], g['client'], g['model'], g['effort']))
