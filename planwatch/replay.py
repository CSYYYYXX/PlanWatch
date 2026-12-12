"""Choose first prompts without exposing the transcript to a grader."""
from random import Random


def sample(turns, args, tz):
    rng = Random(args.seed)
    seen = set()
    result = []
    eligible = 0
    for turn in turns:
        if turn.session in seen:
            continue
        seen.add(turn.session)
        day = turn.at.astimezone(tz).date()
        if args.model and args.model != turn.model:
            continue
        if args.effort and args.effort != turn.effort:
            continue
        if turn.has_attachments or not turn.answer or (turn.tools and not args.include_tools):
            continue
        # Reservoir sampling keeps only the chosen answers in memory.
        eligible += 1
        item = dict(prompt=turn.prompt, answer=turn.answer, date=str(day),
                    model=turn.model, effort=turn.effort, tools=turn.tools)
        if eligible <= args.count:
            result.append(item)
        else:
            index = rng.randrange(eligible)
            if index < args.count:
                result[index] = item
    if not result:
        raise ValueError('没有符合条件的首轮问答。检查筛选条件，或在能还原工作区时加 --include-tools。')
    rng.shuffle(result)
    return result
