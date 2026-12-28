{
const at=i=>document.getElementById(i),q=at('q'),gap=at('gap'),tag=at('tag'),chips=at('chips'),picked=[];
const rows=[...document.querySelectorAll('.tree article')],tagsOf=new Map(rows.map(r=>[r,r.dataset.tags?r.dataset.tags.split(','):[]])),textOf=new Map(rows.map(r=>[r,r.textContent.toLowerCase()]));
// Collapsed: a statement with none above it on the page is one line, its tags and its text, and those below it are folded away; a tap opens it, a tap on its tags closes it
const fold=at('fold'),open=new Set(),upOf=new Map();let top;
for(const r of rows){if(!r.dataset.id)continue;
  if(top&&r.parentNode===top.parentNode&&r.dataset.id.startsWith(top.dataset.id+'/'))upOf.set(r,top);else top=r}
const tops=rows.filter(r=>!upOf.has(r)),below=new Map();for(const t of upOf.values())below.set(t,(below.get(t)||0)+1);
for(const r of tops){const c=r.querySelector('code');if(below.has(r))c.dataset.below=below.get(r);c.onkeydown=e=>{if(e.key==='Enter')c.click()};
  r.addEventListener('click',e=>{if(!fold.checked||e.target.closest('a,button,summary,.own'))return;
    if(!open.has(r))open.add(r);else if(e.target.closest('code'))open.delete(r);else return;show()})}
// every picked tag, plus the text; what is typed for a tag only narrows the tags to pick from
function show(){const t=q.value.trim().toLowerCase(),x=tag.value.trim().toLowerCase(),left=new Set();
  for(const r of rows){const g=tagsOf.get(r),base=(!self.treeKeep||treeKeep(r))&&picked.every(p=>g.includes(p))&&(!gap.checked||'gap' in r.dataset)&&textOf.get(r).includes(t);
    if(base)g.forEach(v=>left.add(v));
    r.toggleAttribute('data-on',base);  // what the filters keep, folded away or not
    r.hidden=!base||fold.checked&&upOf.has(r)&&upOf.get(r).hasAttribute('data-on')&&!open.has(upOf.get(r))}  // folded only under a top the filters keep
  for(const r of tops){const c=r.querySelector('code');r.classList.toggle('mini',fold.checked&&!open.has(r));r.classList.toggle('opened',fold.checked&&open.has(r));
    c.tabIndex=fold.checked?0:-1;c.ariaExpanded=fold.checked?open.has(r):null}
  for(const s of document.querySelectorAll('.tree section,.tree .group')){let n=0;
    for(const r of s.querySelectorAll('article[data-on]'))n+=+(r.dataset.n||1);
    s.hidden=!n;s.querySelector('small').textContent=n}
  // the selector: the tags that still leave a row and contain what is typed, each a button
  at('tags').replaceChildren(...[...left].filter(v=>!picked.includes(v)&&v.toLowerCase().includes(x)).sort().map(v=>{const b=document.createElement('button');b.type='button';b.textContent=v;b.onclick=()=>pick(v);return b}));
  chips.replaceChildren(...picked.map((p,i)=>{const b=document.createElement('button');b.type='button';b.textContent=p+' ×';b.ariaLabel='Remove tag '+p;
    b.onclick=()=>{picked.splice(i,1);show();tag.focus()};return b}));
  at('dispb').classList.toggle('on',!!(picked.length||t||gap.checked));  // a filter is at work
  document.dispatchEvent(new Event('tree'))}
function pick(v){if(!v)return;if(!picked.includes(v))picked.push(v);tag.value='';show()}
tag.oninput=show;
tag.onkeydown=e=>{const x=tag.value.trim().toLowerCase();
  if(e.key==='Enter'&&x){const o=[...at('tags').children].map(o=>o.textContent);pick(o.find(v=>v.toLowerCase()===x)||o[0])}
  else if(e.key==='Backspace'&&!tag.value&&picked.length){picked.pop();show()}};
// the diff page narrows the rows with treeKeep, shows them again with treeShow and follows them on the tree event
self.treeShow=show;q.oninput=gap.onchange=show;fold.onchange=()=>{open.clear();show()};show();
// Display settings, one key for every page: the text size scales the tree and sets the diff's, and what sticks sits under the bar.
const bar=document.querySelector('.bar'),fs=at('fs'),wrap=at('wrap'),db=at('dispb'),DK='vmodel-diff:display',saved=()=>{try{return JSON.parse(localStorage.getItem(DK)||'{}')}catch(e){return {}}};
new ResizeObserver(()=>document.documentElement.style.setProperty('--bh',bar.offsetHeight+'px')).observe(bar);
{const d=saved();if(d.fs)fs.value=d.fs;if(!fs.value)fs.value='13';if(wrap&&d.wrap===false)wrap.checked=false}
function disp(){const s=document.body.style;s.setProperty('--fs',fs.value+'px');s.setProperty('--fz',fs.value/13);if(wrap)document.body.classList.toggle('nowrap',!wrap.checked);
  try{localStorage.setItem(DK,JSON.stringify({...saved(),fs:fs.value,...wrap&&{wrap:wrap.checked}}))}catch(e){}}
fs.onchange=disp;if(wrap)wrap.onchange=disp;disp();
// the settings are a menu under the bar's button
db.onclick=()=>db.ariaExpanded=bar.classList.toggle('open');
// the path, not contains(): a tag's chip is gone from the page by the time its click gets here
addEventListener('click',e=>{if(!e.composedPath().includes(bar)){bar.classList.remove('open');db.ariaExpanded=false}});
}
