// Compact equivalent of TaskProgress for pages that do not ship React.
window.startTask = function(...labels){
  const host=document.querySelector('dialog[open]')||document.body;
  document.querySelectorAll('.work-trace').forEach(el=>el.remove());
  const box=document.createElement('details');box.className='work-trace';
  const summary=document.createElement('summary');summary.setAttribute('aria-live','polite');box.append(summary);
  const list=document.createElement('ol');box.append(list);host.append(box);
  let index=0,at=performance.now(),ended=false;
  const rows=labels.map(label=>{const li=document.createElement('li');li.textContent=label;li.dataset.stage='pending';list.append(li);return li});
  function show(){rows[index].dataset.stage='running';summary.dataset.stage='running';summary.textContent=labels[index]+' · '+(index+1)+'/'+labels.length}
  show();
  return function advance(error){
    if(ended)return;
    const now=performance.now();const duration=now-at;at=now;
    rows[index].dataset.stage=error?'error':'done';rows[index].textContent+=' · '+(duration<1000?Math.round(duration)+' ms':(duration/1000).toFixed(1)+' s');
    if(error||++index===labels.length){ended=true;summary.dataset.stage=error?'error':'done';summary.textContent=error?labels[index]+'未完成 · 请重试':labels.at(-1)+'完成 · '+labels.length+'/'+labels.length;
      if(!error) setTimeout(()=>{if(!box.open)box.remove()},3500)
    }else show();
  }
};
