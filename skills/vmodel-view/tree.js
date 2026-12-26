{
const at=i=>document.getElementById(i),q=at('q'),gap=at('gap'),tag=at('tag'),chips=at('chips'),picked=[];
const rows=[...document.querySelectorAll('.tree article')],tagsOf=new Map(rows.map(r=>[r,r.dataset.tags?r.dataset.tags.split(','):[]])),textOf=new Map(rows.map(r=>[r,r.textContent.toLowerCase()]));
const all=new Set([...tagsOf.values()].flat());
// every picked tag, plus a tag containing what is typed, plus the text
function show(){const t=q.value.trim().toLowerCase(),x=tag.value.trim().toLowerCase(),left=new Set();
  for(const r of rows){const g=tagsOf.get(r),base=(!self.treeKeep||treeKeep(r))&&picked.every(p=>g.includes(p))&&(!gap.checked||'gap' in r.dataset)&&textOf.get(r).includes(t);
    if(base)g.forEach(v=>left.add(v));
    r.hidden=!(base&&(!x||g.some(v=>v.toLowerCase().includes(x))))}
  for(const s of document.querySelectorAll('.tree section,.tree .group')){let n=0;
    for(const r of s.querySelectorAll('article'))if(!r.hidden)n+=+(r.dataset.n||1);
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
self.treeShow=show;q.oninput=gap.onchange=show;show();
}
