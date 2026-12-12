// The browser renders the numerators and denominators calculated by analyze.py.
const metrics = data.metrics;
const names = ['Correction signals', 'Turns with tool errors', 'Calls per tool turn', 'Follow-up rate'];
const definitions = [
  'Share of follow-ups within 60 minutes containing a correction phrase in Chinese or English. Quoted lines and code fences are removed before checking the first 240 characters.',
  'Share of tool-using turns with at least one recorded error. A deliberately failing test also counts.',
  'Total calls divided by the number of turns using tools.',
  'Share of answered turns followed by a user message within 60 minutes. New requests also count.'
];
const modes = ['7','14','30','90','active'];
const isPrivate = data.groups.some(g => 'cases' in g);
const plot = $('plot');
let period = String(data.days);
let selected = 0;
let group = data.groups[0];
let w;
let cursor = null;
let pinned = false;

const label = i => t(metrics[i][2], names[i]);
const percent = i => metrics[i][3] === '%';
const ratio = ([a,b], i) => b ? a/b * (percent(i) ? 100 : 1) : null;
const read = (p,i) => p ? ratio(p.metrics[i], i) : null;
const unit = i => percent(i) ? '%' : t(' 次','');
const format = (v,i) => v === null ? '—' : v.toFixed(1) + unit(i);
const fraction = pair => pair.map(count).join(' / ');
const interval = p => !p || !p.start ? '—' : p.start === p.end ? p.start : p.start + ' – ' + p.end;

function delta(i) {
  const a = read(w.before,i), b = read(w.now,i);
  if (a === null || b === null) return '—';
  if (Math.abs(b-a) < .05) return t('持平','Unchanged');
  const shift = (b > a ? '+' : '−') + Math.abs(b-a).toFixed(1);
  return shift + (percent(i) ? t(' 个百分点',' pp') : unit(i));
}

function svg(tag, attrs, text) {
  const part = document.createElementNS('http://www.w3.org/2000/svg',tag);
  for (const [name, value] of Object.entries(attrs)) part.setAttribute(name, value);
  if (text !== undefined) part.textContent = text;
  return part;
}

function spark(i) {
  const values = w.points.map(p => read(p,i));
  const max = Math.max(1,...values);
  const width = 112 / values.length;
  const bars = svg('svg',{width:112,height:24,'aria-hidden':true});
  values.forEach((v,j) => {
    if (v===null) return;
    const height = Math.max(1, v/max * 23);
    bars.append(svg('rect',{x:(j+.1)*width, y:24-height, width:Math.min(width*.78,9), height,
      class:j>=w.split ? 'current' : ''}));
  });
  return bars;
}

function table() {
  const focus = document.activeElement.closest('#rows button');
  $('rows').replaceChildren();
  metrics.forEach((metric,i) => {
    const row = el('tr',null,i===selected ? 'chosen' : '');
    const heading = el('th');
    heading.scope = 'row';
    const button = el('button',label(i));
    button.setAttribute('aria-pressed', String(selected === i));
    heading.append(button);
    const trend = el('td',null,'history');
    trend.append(spark(i));
    row.append(heading, trend);
    for (const p of [w.before,w.now]) {
      const td = el('td');
      const raw = el('small',fraction(p.metrics[i]));
      const value = el('b',format(read(p,i),i));
      td.append(raw,value);
      row.append(td);
    }
    const change = delta(i);
    const diff = el('td',change.replace(' 个百分点',''));
    if (change.endsWith(' 个百分点')) diff.append(el('span',' 个百分点','pp'));
    row.append(diff);
    row.onclick = () => {
      selected = i;
      redraw();
      if (window.matchMedia('(max-width:760px)').matches && $('heading').getBoundingClientRect().top < 0)
        $('heading').scrollIntoView({block:'start'});
    };
    $('rows').append(row);
  });
  if (focus) $('rows').children[selected].querySelector('button').focus({preventScroll:true});
}

function drawChart() {
  const chart = $('chart');
  const width = plot.clientWidth, height = plot.clientHeight;
  if (!width) return;
  const left = width < 420 ? 36 : 48, right = width - 19;
  const top = 19, floor = height-32;
  chart.replaceChildren();
  const periods = [w.points.slice(w.split), w.points.slice(0,w.split)];
  const size = Math.max(...periods.map(s => s.length));
  const values = w.points.map(p => read(p,selected));
  const max = Math.max(1,...values);
  const step = percent(selected) ? Math.ceil(max/20)*5 : Math.max(1,Math.ceil(max/4));
  const x = i => size===1 ? (left+right)/2 : left + i*(right-left)/(size-1);
  const y = v => floor - v/(4*step)*(floor-top);
  const blank = values.every(v => v===null);
  $('empty').hidden = !blank;
  $('empty').textContent = t('这段时间没有可用记录','No observations for this period');
  plot.tabIndex = blank ? -1 : 0;
  plot.setAttribute('aria-label',label(selected));
  plot.setAttribute('aria-valuemax',size);
  const guide = svg('g',{});
  for (let i=0; i<=4; i++) {
    const v = step*i;
    guide.append(svg('line',{x1:left,y1:y(v),x2:right,y2:y(v),class:'grid'}));
    guide.append(svg('text',{x:left-10,y:y(v)+4,'text-anchor':'end'},v+(percent(selected)?'%':'')));
  }
  const ticks = Math.min(size, Math.max(2, Math.floor((right-left)/68)+1));
  for (let i=0;i<ticks;i++) {
    const j = ticks===1 ? 0 : Math.round(i*(size-1)/(ticks-1));
    const point = periods[0][j] || periods[1][j];
    const text = period==='active' ? t('第 '+(j*w.step+1)+' 天','Day '+(j*w.step+1)) : point.start.slice(5).replace('-','/');
    guide.append(svg('text',{x:x(j),y:floor+23,'text-anchor':'middle'},text));
  }
  chart.append(guide);
  // A missing denominator breaks the path. A real zero stays on the baseline.
  for (const side of [1,0]) {
    const suffix = side ? ' prior' : '';
    let run = [];
    function flush() {
      if (!run.length) return;
      const path = 'M' + run.map(j => x(j)+' '+y(read(periods[side][j],selected))).join(' L');
      if (!side && run.length > 1) {
        const area = path+' L'+x(run[run.length-1])+' '+floor+' H'+x(run[0])+' Z';
        chart.append(svg('path',{d:area,class:'area'}));
      }
      chart.append(svg('path',{d:path,class:'trace'+suffix}));
      for (const j of run) {
        if ((size<=16 && width>=500 && !side) || run.length===1 || j===run[run.length-1]) {
          chart.append(svg('circle',{cx:x(j),cy:y(read(periods[side][j],selected)),r:side?2.6:3.4,class:'dot'+suffix}));
        }
      }
      run = [];
    }
    periods[side].forEach((p,j) => { if(read(p,selected)===null) flush(); else run.push(j); });
    flush();
  }
  const marker = svg('g',{});
  chart.append(marker);
  function inspect(j) {
    cursor = j;
    marker.replaceChildren();
    const tip = $('tip');
    tip.replaceChildren();
    tip.hidden = j===null || blank;
    const k = j===null ? size-1 : j;
    const speech = [];
    plot.setAttribute('aria-valuenow',k+1);
    if (j!==null) marker.append(svg('line',{x1:x(k),y1:top,x2:x(k),y2:floor,id:'focusLine'}));
    periods.forEach((points,side) => {
      const p = points[k];
      const v = read(p,selected);
      const text = interval(p)+'  '+format(v,selected);
      const meta = p ? fraction(p.metrics[selected]) : '—';
      speech.push(text+' ('+meta+')');
      if(j===null) return;
      if(v!==null) marker.append(svg('circle',{cx:x(k),cy:y(v),r:4.5,class:side?'dot prior':'dot'}));
      const row = el('div',null,'key');
      row.append(el('span',interval(p)),el('b',format(v,selected)),el('span',meta,'subtle'));
      tip.append(row);
    });
    plot.setAttribute('aria-valuetext',speech.join(' / '));
    if (j!==null) {
      tip.style.left = Math.max(0, Math.min(width-tip.offsetWidth, x(k)>width/2 ?
        x(k)-tip.offsetWidth-14 : x(k)+14))+'px';
    }
  }
  const nearest = e => Math.max(0,Math.min(size-1,Math.round((e.clientX-plot.getBoundingClientRect().left-left)/(right-left)*(size-1))));
  plot.onpointermove = e => { if(!pinned && e.pointerType!=='touch') inspect(nearest(e)); };
  plot.onpointerleave = () => { if(!pinned) inspect(null); };
  plot.onclick = e => {
    const i = nearest(e);
    pinned = !(pinned && cursor===i);
    inspect(pinned ? i : null);
  };
  plot.onfocus = () => { if(plot.matches(':focus-visible')) inspect(size-1); };
  plot.onblur = () => { pinned=false; inspect(null); };
  plot.onkeydown = e => {
    const index = cursor===null ? size-1 : cursor;
    const jump = {ArrowLeft:index-1, ArrowRight:index+1, ArrowDown:index-1, ArrowUp:index+1, Home:0, End:size-1};
    if (e.key==='Escape') { pinned=false; inspect(null); }
    if (Object.hasOwn(jump,e.key)) {
      e.preventDefault();
      inspect(Math.max(0,Math.min(size-1,jump[e.key])));
    }
  };
  inspect(cursor);
}

function cases() {
  $('cases').hidden = !isPrivate;
  if (!isPrivate) return;
  const entries = group.cases.filter(c => c.date >= (w.before.start || w.now.start) && c.date <= w.now.end);
  $('caseCount').textContent = t('疑似纠正','Correction signals')+' · '+entries.length;
  $('entries').replaceChildren();
  for (const c of entries) {
    const details = el('details');
    const summary = el('summary');
    summary.append(el('small',c.date),document.createTextNode(c.reply.slice(0,75)));
    details.append(summary);
    for (const [title, text] of [[t('请求','Request'),c.prompt],[t('回答','Answer'),c.answer],[t('追问','Follow-up'),c.reply]]) {
      details.append(el('h3',title),el('pre',text));
    }
    $('entries').append(details);
  }
}

function redraw() {
  w = group.periods[period];
  pinned = false;
  cursor = null;
  document.title = group.model+' · PlanWatch';
  $('modelName').textContent = group.model;
  $('context').textContent = [group.client,group.effort || t('档位未知','Effort unknown'),
    count(w.before.turns+w.now.turns)+t(' 轮',' turns')].join('   /   ');
  for (const b of $('ranges').children) b.setAttribute('aria-pressed',b.dataset.p===period);
  $('heading').textContent = label(selected);
  const score = read(w.now,selected);
  $('value').textContent = score === null ? '—' : score.toFixed(1);
  if (score!==null) $('value').append(el('small',unit(selected)));
  $('delta').textContent = delta(selected)==='—' ? '' : delta(selected);
  $('legend').replaceChildren();
  for (const [text,p] of [[t('本期','Current'),w.now],[t('上期','Previous'),w.before]]) {
    const key = el('div',text,'key');
    key.append(el('time',interval(p)));
    $('legend').append(key);
  }
  const n = Math.min(w.before.metrics[selected][1], w.now.metrics[selected][1]);
  $('low').hidden = n>=10;
  $('low').textContent = n ? t('至少一期的分母不足 10，留意原始计数。','At least one denominator is below 10.') :
    t('缺少可比样本，横线表示没有分母。','A dash indicates a missing denominator.');
  const active = w.now.active+w.before.active;
  const bin = period==='active' ? t(' 个活跃日',' active days') : t(' 天',' days');
  $('scope').textContent = [count(active)+t(' 个活跃日',' active days'),
    w.step>1 ? t('每点最多 ','Up to ')+w.step+bin : t('按日','Daily'), data.tz].join('   /   ');
  table();
  drawChart();
  cases();
}

modes.forEach(mode => {
  const button = el('button');
  button.dataset.p = mode;
  button.onclick = () => {period=mode; redraw();};
  $('ranges').append(button);
});
$('model').onchange = () => {group=data.groups[$('model').selectedIndex]; redraw();};

$('download').onclick = () => {
  const fields = [...new Set(metrics.flatMap(m => m.slice(0,2)))];
  const rows = [['period','start','end','active_days','turns',...fields]];
  // Export each bucket and both totals without copying model names or messages.
  function push(key,p) {
    const counts = {};
    metrics.forEach(([num,den],i) => { [counts[num],counts[den]] = p.metrics[i]; });
    rows.push([key,p.start,p.end,p.active,p.turns,...fields.map(f => counts[f])]);
  }
  push('previous_total',w.before);
  push('current_total',w.now);
  w.points.forEach((p,i) => push(i<w.split?'previous':'current',p));
  downloadCSV('planwatch-'+w.now.end+'.csv',rows);
};

initPage(() => {
  $('model').replaceChildren(...data.groups.map((g,i) =>
    new Option([g.model,g.client,g.effort||t('档位未知','Effort unknown'),count(g.turns)+t(' 轮',' turns')].join(' / '),i)));
  $('model').selectedIndex = data.groups.indexOf(group);
  $('definitions').replaceChildren();
  metrics.forEach((m,i) => $('definitions').append(el('dt',label(i)),el('dd',t(m[4],definitions[i]))));
  const st = data.stats;
  $('stats').textContent = st.files ?
    t('文件 '+st.files+'，排除 '+st.skipped+' 个文件或子会话，异常记录 '+st.malformed+' 条。',
      st.files+' files, '+st.skipped+' exclusions, '+st.malformed+' malformed records.') : '';
  for (const b of $('ranges').children) {
    b.textContent = b.dataset.p==='active' ? t('全部','All') : b.dataset.p+t(' 天','D');
  }
  redraw();
}, isPrivate);
new ResizeObserver(drawChart).observe(plot);
