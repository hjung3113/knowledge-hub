var DATA=JSON.parse(document.getElementById('flow-data').textContent);
var REV=DATA.revision, steps=DATA.steps;
var current=0, filter='all', timer=null;
var svgNS='http://www.w3.org/2000/svg';
function el(tag,attrs){var e=document.createElementNS(svgNS,tag);for(var k in attrs)e.setAttribute(k,attrs[k]);return e;}
var diagram=document.getElementById('diagram');
var W=Number(diagram.getAttribute('width'));
var pG=document.getElementById('participants'), lG=document.getElementById('lifelines');
var gap=W/DATA.participants.length;
var boxW=Math.min(200,gap-20);
var participants=DATA.participants.map(function(p,i){return {id:p.id,label:p.label,desc:p.desc,x:Math.round(gap*(i+.5))};});
var byId={};
participants.forEach(function(p,i){
  byId[p.id]=p;
  var g=el('g',{class:'participant','data-i':i});
  var r=el('rect',{x:p.x-boxW/2,y:14,width:boxW,height:46,rx:10});
  var label=el('text',{x:p.x,y:38,'text-anchor':'middle','dominant-baseline':'middle','font-size':14,'font-weight':700,fill:'var(--text-primary)'});
  label.textContent=p.label;
  g.appendChild(r);g.appendChild(label);
  g.addEventListener('click',function(){showParticipant(i);});
  pG.appendChild(g);
});

// Rough text width for layout: Hangul and other wide glyphs ~13px, others ~7.4px at 13px.
function textWidth(s,size){var w=0;for(var i=0;i<s.length;i++){w+=s.charCodeAt(i)>0x2e80?1:.57;}return w*(size||13);}
function clampCenter(cx,w){return Math.max(8+w/2,Math.min(W-8-w/2,cx));}

var stepParticipants=steps.map(function(){return new Set();});
var rowY=68;
function stepIndex(n){return n-1;}
function hit(group,x,width){group.appendChild(el('rect',{x:x,y:rowY,width:width,height:34,fill:'transparent'}));}
function drawMessage(parent,m,right){
  var from=byId[m.from], to=byId[m.to], y=rowY+24, self=from===to;
  var label=m.step+'. '+m.label, w=textWidth(label);
  var group=el('g',{class:'step','data-i':stepIndex(m.step)});
  var lineAttrs={class:m.response?'line resp':'line','marker-end':'url(#arr)'};
  var line, text;
  if(self){
    var onRight=from.x+45+w<=right-4, dir=onRight?1:-1;
    line=el('path',Object.assign({},lineAttrs,{d:'M '+from.x+' '+(y-12)+' h '+(36*dir)+' v 12 L '+from.x+' '+y}));
    text=el('text',{x:from.x+45*dir,y:y-2,'text-anchor':onRight?'start':'end',class:'message-label'});
    hit(group,onRight?from.x-8:from.x-53-w,w+61);
  }else{
    line=el('line',Object.assign({},lineAttrs,{x1:from.x,y1:y,x2:to.x,y2:y}));
    text=el('text',{x:clampCenter((from.x+to.x)/2,w),y:y-8,'text-anchor':'middle',class:'message-label'});
    hit(group,Math.min(from.x,to.x)-8,Math.abs(from.x-to.x)+16);
  }
  var number=el('tspan',{class:'number'}); number.textContent=m.step+'. '; text.appendChild(number);
  var caption=el('tspan',{}); caption.textContent=m.label; text.appendChild(caption);
  group.appendChild(line); group.appendChild(text);
  group.addEventListener('click',function(){setStep(stepIndex(m.step),true);});
  parent.appendChild(group);
  stepParticipants[stepIndex(m.step)].add(from).add(to);
  rowY+=34;
}
function noteBox(n){
  var xs=n.over.map(function(id){return byId[id].x;});
  var w=Math.max(textWidth(n.label,12)+24, Math.max.apply(null,xs)-Math.min.apply(null,xs)+120);
  return {w:w,cx:clampCenter((Math.min.apply(null,xs)+Math.max.apply(null,xs))/2,w)};
}
function drawNote(parent,n){
  var ps=n.over.map(function(id){return byId[id];});
  var b=noteBox(n), w=b.w, cx=b.cx;
  var group=el('g',{class:'step','data-i':stepIndex(n.step)});
  group.appendChild(el('rect',{x:cx-w/2,y:rowY+6,width:w,height:24,rx:4,class:'note-box'}));
  var text=el('text',{x:cx,y:rowY+22,'text-anchor':'middle',class:'note-label'});
  text.textContent=n.label;
  group.appendChild(text);
  group.addEventListener('click',function(){setStep(stepIndex(n.step),true);});
  parent.appendChild(group);
  ps.forEach(function(p){stepParticipants[stepIndex(n.step)].add(p);});
  rowY+=34;
}
function span(items){
  var lo=Infinity;
  items.forEach(function(it){
    if(it.operands){it.operands.forEach(function(o){lo=Math.min(lo,span(o[1]));});}
    else if(it.note){it.over.forEach(function(id){lo=Math.min(lo,byId[id].x);});}
    else{lo=Math.min(lo,byId[it.from].x,byId[it.to].x);}
  });
  return lo;
}
// Width a frame needs so that every nested heading stays inside its own box.
function need(item,level){
  var n=0;
  item.operands.forEach(function(op,i){
    var head=item.kind==='transaction'?op[0]:((i===0?item.kind:'else')+' ['+op[0]+']');
    n=Math.max(n,2*INSET*level+textWidth(head)+24);
    op[1].forEach(function(c){if(c.operands)n=Math.max(n,need(c,level+1));});
  });
  return n;
}
var INSET=8;
// Leftmost x a frame needs so that self-message labels pushed to the left stay inside it.
function selfLeft(items,right,level){
  var lo=Infinity;
  items.forEach(function(it){
    if(it.operands){it.operands.forEach(function(op){lo=Math.min(lo,selfLeft(op[1],right-INSET,level+1));});return;}
    if(it.note){var b=noteBox(it);lo=Math.min(lo,b.cx-b.w/2-INSET*level-4);return;}
    if(it.from!==it.to) return;
    var x=byId[it.from].x, w=textWidth(it.step+'. '+it.label);
    if(x+45+w>right-4) lo=Math.min(lo,x-53-w-INSET*level-4);
  });
  return lo;
}
function drawSequence(parent,items,left,right){
  items.forEach(function(item){
    if(!item.operands){ if(item.note) drawNote(parent,item); else drawMessage(parent,item,right); return; }
    var tx=item.kind==='transaction';
    var x=tx?Math.max(left,Math.min(span([item])-55,right-need(item,0),selfLeft([item],right,0))):left;
    var width=right-x, top=rowY;
    var group=el('g',{'data-frame':item.kind});
    var box=el('rect',{x:x,y:top,width:width,rx:tx?8:0,class:tx?'tx-box':'fragment-box'});
    group.appendChild(box);
    item.operands.forEach(function(op,i){
      var operand=el('g',{class:'operand'});
      if(i>0) operand.appendChild(el('line',{x1:x,x2:right,y1:rowY,y2:rowY,class:'operand-divider'}));
      var heading=el('text',{x:x+INSET+2,y:rowY+18,class:tx?'operand-heading tx-heading':'operand-heading'});
      heading.textContent=tx?op[0]:((i===0?item.kind:'else')+' ['+op[0]+']');
      operand.appendChild(heading);
      rowY+=24;
      drawSequence(operand,op[1],x+INSET,right-INSET);
      rowY+=6;
      group.appendChild(operand);
    });
    box.setAttribute('height',rowY-top);
    parent.appendChild(group);
    rowY+=10;
  });
}
drawSequence(document.getElementById('sequence'),DATA.sequence,18,W-18);
diagram.setAttribute('viewBox','0 0 '+W+' '+rowY);
diagram.setAttribute('height',rowY);
participants.forEach(function(p){lG.appendChild(el('line',{x1:p.x,y1:60,x2:p.x,y2:rowY-4,class:'lifeline'}));});

function revealDetail(){
  if(!window.matchMedia('(max-width:720px)').matches) return;
  var detailTop=document.getElementById('detail').getBoundingClientRect().top;
  var controls=document.querySelector('.controls').getBoundingClientRect();
  if(detailTop<controls.bottom||detailTop+64>window.innerHeight){window.scrollBy(0,detailTop-controls.height-8);}
}
function phaseOf(key){return DATA.phases.filter(function(p){return p.key===key;})[0];}
function phaseMeta(key){var p=phaseOf(key);return ['PHASE '+(p.index<10?'0':'')+p.index+' · '+p.label,p.cls];}
function renderList(){
  var list=document.getElementById('stepList');
  var focused=document.activeElement&&document.activeElement.classList.contains('step-item')?document.activeElement.dataset.i:null;
  list.innerHTML='';
  steps.forEach(function(s,i){
    if(filter!=='all'&&s.phase!==filter) return;
    var b=document.createElement('button'); b.className='step-item'+(i===current?' active':'');
    b.innerHTML='<span class="n">'+(i+1)+'</span><span><b></b><span></span></span>';
    b.querySelector('b').textContent=s.title; b.querySelectorAll('span')[2].textContent=s.short+' · '+s.fromLabel+' → '+s.toLabel;
    b.dataset.i=i;
    b.addEventListener('click',function(){setStep(i,true,true);});
    list.appendChild(b);
  });
  if(focused!==null){var again=list.querySelector('.step-item[data-i="'+focused+'"]');if(again)again.focus();}
}
// Bring the active step's first message into view when the controls move it (wide screens only;
// on phones the detail card is revealed instead).
function revealMessage(){
  if(window.matchMedia('(max-width:720px)').matches) return;
  var g=document.querySelector('.step.active'); if(!g) return;
  var r=g.getBoundingClientRect(), top=document.querySelector('.controls').getBoundingClientRect().bottom;
  if(r.top<top+8||r.bottom>window.innerHeight-8) g.scrollIntoView({block:'center'});
}
function setStep(i,stopPlay,fromList){
  if(stopPlay) stop();
  current=Math.max(0,Math.min(steps.length-1,i));
  var s=steps[current];
  document.querySelectorAll('.step').forEach(function(g){
    var gi=Number(g.dataset.i);
    g.classList.toggle('active',gi===current);
    g.classList.toggle('dim',filter!=='all'&&steps[gi].phase!==filter);
  });
  document.querySelectorAll('.participant').forEach(function(g,gi){g.classList.toggle('active',stepParticipants[current].has(participants[gi]));});
  var pm=phaseMeta(s.phase);
  var ph=document.getElementById('dPhase'); ph.textContent=pm[0]; ph.className='phase '+pm[1];
  document.getElementById('dTitle').textContent=s.title;
  document.getElementById('dDesc').textContent=s.desc;
  document.getElementById('dCode').textContent=s.code;
  document.getElementById('dFrom').textContent=s.fromLabel;
  document.getElementById('dTo').textContent=s.toLabel;
  document.getElementById('dEvidence').textContent=s.evidence;
  var refs=document.getElementById('dRefs'), rev=document.createElement('code'); rev.textContent=REV.slice(0,7);
  refs.textContent='근거 · analytics-platform@'; refs.appendChild(rev); refs.appendChild(document.createTextNode(' · '+s.refs));
  document.getElementById('counter').textContent=(current+1)+' / '+steps.length;
  document.getElementById('bar').style.width=((current+1)/steps.length*100)+'%';
  renderList();
  if(stopPlay) revealDetail();
  if(!fromList&&started) revealMessage();
}
function showParticipant(i){
  stop();
  var p=participants[i];
  var ph=document.getElementById('dPhase'); ph.textContent='PARTICIPANT'; ph.className='phase p-1';
  document.getElementById('dTitle').textContent=p.label;
  document.getElementById('dDesc').textContent=p.desc;
  document.getElementById('dCode').textContent='위치: 시퀀스 다이어그램 '+(i+1)+'번째 열';
  document.getElementById('dFrom').textContent='—'; document.getElementById('dTo').textContent='—'; document.getElementById('dEvidence').textContent='—';
  document.getElementById('dRefs').textContent='근거 · flow.mdx의 참여자 정의와 동일합니다.';
  document.querySelectorAll('.participant').forEach(function(g,gi){g.classList.toggle('active',gi===i);});
  revealDetail();
}
function goPhase(ph){
  filter=ph;
  document.querySelectorAll('.tab').forEach(function(t){t.setAttribute('aria-selected',t.dataset.filter===ph?'true':'false');});
  var first=steps.findIndex(function(s){return s.phase===ph;});
  setStep(first<0?0:first,true);
}
document.querySelectorAll('.tab').forEach(function(t){
  t.addEventListener('click',function(){
    filter=t.dataset.filter;
    document.querySelectorAll('.tab').forEach(function(x){x.setAttribute('aria-selected',x===t?'true':'false');});
    if(filter==='all'){setStep(current,true);}else{goPhase(filter);}
  });
});
function play(){
  if(timer){stop();return;}
  revealDetail();
  document.getElementById('playBtn').textContent='⏸ 일시정지';
  timer=setInterval(function(){
    if(current>=steps.length-1){stop();return;}
    setStep(current+1,false);
    document.getElementById('playBtn').textContent='⏸ 일시정지';
  },2100);
}
function stop(){if(timer){clearInterval(timer);timer=null;} document.getElementById('playBtn').textContent='▶ 재생';}
document.getElementById('playBtn').addEventListener('click',play);
document.getElementById('prevBtn').addEventListener('click',function(){setStep(current-1,true);});
document.getElementById('nextBtn').addEventListener('click',function(){setStep(current+1,true);});
document.addEventListener('keydown',function(e){
  if(e.key==='ArrowRight') setStep(current+1,true);
  if(e.key==='ArrowLeft') setStep(current-1,true);
});
var started=false;
setStep(0,false);
started=true;
