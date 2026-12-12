const {client,items} = data;
let index = 0;
const pad = n => String(n).padStart(2,'0');
const outcomes = {
  '11':['两次都通过','Both passed'],
  '10':['退步 · 仅旧回答通过','Regression · only the original passed'],
  '01':['改善 · 仅新回答通过','Gain · only the new answer passed'],
  '00':['两次都未通过','Neither passed']
};

function updateScores() {
  const scored = items.filter(q=>q.vote);
  const skips = items.filter(q=>q.skip).length;
  const total = v => scored.filter(q => q.vote===v).length;
  const rate = v => scored.length ? (100*(total('11')+total(v))/scored.length).toFixed(1)+'%' : '—';
  const fields = [
    [t('已评分','Scored'),scored.length+' / '+items.length],
    [t('已跳过','Skipped'),skips],
    [t('旧回答通过率','Old pass rate'),rate('10')],
    [t('新回答通过率','New pass rate'),rate('01')],
    [t('退步','Regressions'),total('10')],
    [t('改善','Gains'),total('01')]
  ];
  $('score').replaceChildren(...fields.map(([name,value])=>{
    const item = el('div');
    item.append(el('span',name,'subtle'),el('strong',value));
    return item;
  }));
  $('jump').replaceChildren(...items.map((q,i)=>{
    const status = q.skip ? t('跳过','Skipped') : q.vote ? t(...outcomes[q.vote]) : t('待评分','Pending');
    return new Option(pad(i+1)+'   '+status,i);
  }));
  $('jump').selectedIndex = index;
  $('track').replaceChildren(...items.map((q,i)=>el('i',null,i===index?'here':q.skip?'skipped':q.vote?'done':'')));
  $('track').hidden = items.length>80;
}

function show() {
  const q = items[index];
  $('counter').textContent = pad(index+1)+' / '+pad(items.length);
  $('meta').textContent = [q.date,client,q.model,q.effort].filter(Boolean).join('  /  ');
  $('prompt').textContent = q.prompt;
  $('copyText').textContent = t('复制问题','Copy');
  $('candidate').value = q.fresh || '';
  $('candidate').placeholder = t('粘贴待测助手的回答','Paste the new answer here');
  $('warning').hidden = !q.tools;
  $('prev').disabled = index===0;
  $('advance').disabled = index===items.length-1;
  $('review').hidden = !q.open;
  $('input').hidden = !!q.open;
  $('reveal').hidden = !!q.open;
  $('reveal').disabled = !$('candidate').value.trim();
  $('next').hidden = !q.open;
  $('skip').textContent = q.skip ? t('取消跳过','Unskip') : q.vote ? t('撤销评分','Undo score') : t('跳过','Skip');
  $('next').textContent = index+1 < items.length ? t('下一题','Next') :
    items.some(item => !item.vote && !item.skip) ? t('回到待评题','Find pending') : t('导出评分','Export scores');
  $('next').disabled = !q.vote && !q.skip;
  const pair = q.flip ? [q.fresh,q.answer] : [q.answer,q.fresh];
  $('a').textContent = q.open ? pair[0] : '';
  $('b').textContent = q.open ? pair[1] : '';
  const old = t('原回答','Original'), fresh = t('新回答','New');
  $('hA').textContent = 'A'+(q.vote ? '  /  '+(q.flip ? fresh : old) : '');
  $('hB').textContent = 'B'+(q.vote ? '  /  '+(q.flip ? old : fresh) : '');
  $('verdict').textContent = q.skip ? t('已跳过','Skipped') : q.vote ? t(...outcomes[q.vote]) : '';
  for (const el of $('votes').children) el.setAttribute('aria-pressed',String(el.dataset.pass===q.pick));
  updateScores();
}

function go(i) {
  index = i;
  show();
  $('question').scrollIntoView({block:'nearest'});
}
$('prev').onclick = () => go(index-1);
$('advance').onclick = () => go(index+1);
$('jump').onchange = () => go($('jump').selectedIndex);
$('next').onclick = () => {
  if (index+1 < items.length) return go(index+1);
  const pending = items.findIndex(q=>!q.vote && !q.skip);
  if (pending>=0) go(pending);
  else $('download').click();
};
$('candidate').oninput = () => {
  items[index].fresh = $('candidate').value;
  $('reveal').disabled = !$('candidate').value.trim();
};
$('candidate').onkeydown = e => {
  if ((e.ctrlKey || e.metaKey) && e.key==='Enter') $('reveal').click();
};
$('reveal').onclick = () => {
  const q = items[index];
  q.flip = Math.random()<0.5;
  q.open = true;
  q.skip = false;
  show();
  $('review').scrollIntoView({block:'nearest'});
};
for (const b of $('votes').children) b.onclick = () => {
  const q = items[index];
  q.pick = b.dataset.pass;
  // Store original first, independent of the A/B ordering seen on screen.
  q.vote = q.flip ? q.pick[1]+q.pick[0] : q.pick;
  q.skip = false;
  show();
};
$('edit').onclick = () => {
  Object.assign(items[index],{open:false,vote:null,pick:null,skip:false});
  show();
  $('candidate').focus();
};
$('skip').onclick = () => {
  const q = items[index];
  if (q.vote) {
    q.vote = q.pick = null;
  } else {
    q.skip = !q.skip;
    if (q.skip && index+1 < items.length) return go(index+1);
  }
  show();
};
$('copy').onclick = async () => {
  const selected = index;
  try {
    await navigator.clipboard.writeText(items[index].prompt);
    if (selected===index) $('copyText').textContent = t('已复制','Copied');
  } catch {
    if (selected!==index) return;
    window.getSelection().selectAllChildren($('prompt'));
    $('copyText').textContent = t('按 Ctrl/Cmd + C','Press Ctrl/Cmd + C');
  }
};
$('download').onclick = () => {
  const rows = [['number','skipped','old_pass','new_pass']];
  items.forEach((q,i)=>rows.push([i+1,Number(!!q.skip),...(q.vote||['',''])]));
  downloadCSV('planwatch-scores.csv',rows);
};

$('help').dataset.labelZh = '评分规则';
$('help').dataset.labelEn = 'Scoring';
$('help').querySelector('span').dataset.zh = '评分规则';
$('help').querySelector('span').dataset.en = 'Scoring';
initPage(() => {
  document.title = t('旧题重测','Replay')+' · PlanWatch';
  show();
},true);
