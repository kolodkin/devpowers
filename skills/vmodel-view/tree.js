{
const at=i=>document.getElementById(i),q=at('q'),gap=at('gap'),tag=at('tag'),chips=at('chips'),picked=[];
const rows=[...document.querySelectorAll('.tree article')],tagsOf=new Map(rows.map(r=>[r,r.dataset.tags?r.dataset.tags.split(','):[]])),textOf=new Map(rows.map(r=>[r,r.textContent.toLowerCase()]));
const all=new Set([...tagsOf.values()].flat());
// Collapsed: only the headings of the first two tags show; one opens to its statements with none above them, and such a statement's button opens those below it
const fold=at('fold'),open=new Set(),upOf=new Map(),btns=new Map();let top;
for(const r of rows){if(!r.dataset.id)continue;
  if(top&&r.parentNode===top.parentNode&&r.dataset.id.startsWith(top.dataset.id+'/'))upOf.set(r,top);else top=r}
for(const t of new Set(upOf.values())){const b=document.createElement('button');b.type='button';b.className='fold';
  b.onclick=()=>{open.has(t)?open.delete(t):open.add(t);show()};t.firstElementChild.append(b);btns.set(t,b)}
const below=t=>[...upOf.values()].filter(u=>u===t).length;for(const [t,b] of btns)b.dataset.n=below(t);
const heads=[...document.querySelectorAll('.tree .group>h3')];
for(const h of heads){h.onclick=()=>{if(!fold.checked)return;const g=h.parentNode;open.has(g)?open.delete(g):open.add(g);show()};h.onkeydown=e=>{if(e.key==='Enter')h.onclick()}}
// every picked tag, plus a tag containing what is typed, plus the text
function show(){const t=q.value.trim().toLowerCase(),x=tag.value.trim().toLowerCase(),left=new Set();
  for(const r of rows){const g=tagsOf.get(r),base=(!self.treeKeep||treeKeep(r))&&picked.every(p=>g.includes(p))&&(!gap.checked||'gap' in r.dataset)&&textOf.get(r).includes(t);
    if(base)g.forEach(v=>left.add(v));
    const on=base&&(!x||g.some(v=>v.toLowerCase().includes(x))),grp=r.parentNode.classList.contains('group')&&r.parentNode;
    r.toggleAttribute('data-on',on);  // what the filters keep, folded away or not
    r.hidden=!on||fold.checked&&(grp&&!open.has(grp)||upOf.has(r)&&!open.has(upOf.get(r)))}
  for(const h of heads){h.classList.toggle('folds',fold.checked);h.tabIndex=fold.checked?0:-1;h.ariaExpanded=fold.checked?open.has(h.parentNode):null}
  for(const [t,b] of btns){b.hidden=!fold.checked;b.ariaExpanded=open.has(t);b.textContent=(open.has(t)?'▾ ':'▸ ')+b.dataset.n+' below'}
  for(const s of document.querySelectorAll('.tree section,.tree .group')){let n=0;
    for(const r of s.querySelectorAll('article[data-on]'))n+=+(r.dataset.n||1);
    s.hidden=!n;s.querySelector('small').textContent=n}
  // offer only tags that still leave a row; the browser matches them by "contains"
  at('tags').replaceChildren(...[...left].filter(v=>!picked.includes(v)).sort().map(v=>new Option(v,v)));
  chips.replaceChildren(...picked.map((p,i)=>{const b=document.createElement('button');b.type='button';b.textContent=p+' ×';b.ariaLabel='Remove tag '+p;
    b.onclick=()=>{picked.splice(i,1);show();tag.focus()};return b}));
  document.dispatchEvent(new Event('tree'))}
function pick(v){if(!v)return;if(!picked.includes(v))picked.push(v);tag.value='';show()}
// a choice from the list, unlike typing, has no inputType or says it replaced the text
tag.oninput=e=>all.has(tag.value)&&(!e.inputType||e.inputType==='insertReplacementText')?pick(tag.value):show();
tag.onkeydown=e=>{const x=tag.value.trim().toLowerCase();
  if(e.key==='Enter'&&x){const o=[...at('tags').options].map(o=>o.value);pick(o.find(v=>v.toLowerCase()===x)||o.find(v=>v.toLowerCase().includes(x)))}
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
// on a phone the settings are a popup under the bar's button
db.onclick=()=>db.ariaExpanded=bar.classList.toggle('open');
addEventListener('click',e=>{if(!bar.contains(e.target)){bar.classList.remove('open');db.ariaExpanded=false}});
}
