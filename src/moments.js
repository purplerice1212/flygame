// Trial routes and replays use a separate drawing layer. Only applyMove commits a move.
const Moments=(()=>{
  const el=id=>document.getElementById(id);
  const teams={red:'紅隊',blue:'藍隊',green:'綠隊',yellow:'黃隊'};
  const colors={red:'#ff759a',blue:'#49d9ff',green:'#50e6b0',yellow:'#ffd766'};
  let app, pending, endTimer, frame;
  const empty=()=>({stats:{},clips:[],win:null,partial:false});
  const reduced=()=>matchMedia('(prefers-reduced-motion: reduce)').matches;
  function init(game){
    app=game;
    for(const id of ['trial','auto-replay']){
      try{
        const saved=localStorage.getItem('skybound-'+id);
        if(saved!==null) el(id).checked=saved==='1';
      }catch{}
      el(id).onchange=()=>{
        try{localStorage.setItem('skybound-'+id,el(id).checked?'1':'0');}catch{}
        clear();
        if(id==='trial') app.showToast(el(id).checked?'揀飛機預覽路線，再按確認行棋':'已回復直接行棋');
      };
    }
    el('cancel-flight').onclick=cancel;
    el('confirm-flight').onclick=confirmMove;
    el('moments').onclick=()=>{
      const list=el('clips');
      list.hidden=!list.hidden;
      el('moments').setAttribute('aria-expanded',String(!list.hidden));
      if(!list.hidden) list.scrollIntoView({block:'nearest'});
    };
    el('passes').onclick=()=>window.showWinnerModal(app.state.winner,{finishOrder:app.state.finishOrder});
    el('passenger').onchange=el('private-pass').onchange=drawTicket;
    el('download-pass').onclick=()=>{
      const link=document.createElement('a');
      link.download='Skybound-'+el('passenger').value+'.png';
      link.href=el('ticket').toDataURL('image/png');
      link.click();
    };
    el('replay-win').onclick=()=>{
      closeDialogSafe(el('dialog-victory'));
      play(app.state.journal.win);
    };
  }
  function stop(){
    clearTimeout(endTimer);
    cancelAnimationFrame(frame);
    el('route').replaceChildren();
    el('replay-label').hidden=true;
  }
  function cancel(){
    if(!pending) return;
    pending=null;
    stop();
    el('choice').hidden=true;
    document.querySelectorAll('#movables [aria-pressed]').forEach(b=>b.removeAttribute('aria-pressed'));
  }
  function clear(){cancel();stop();}
  function key(e){
    if(pending && e.key==='Escape'){e.preventDefault();cancel();return true;}
    if(pending && e.key==='Enter' && !e.target.closest('button,summary')){
      e.preventDefault();confirmMove();return true;
    }
    return e.code==='Space' && !!e.target.closest('.flight-tools, #choice, #clips, #passes, #btn-replay-last');
  }
  function confirmMove(){
    if(!pending) return;
    const {move,source}=pending;
    if(!app.state.legalMoves.includes(move)){cancel();return;}
    app.applyMove(move,source,true);
  }
  function destination(to){
    if(to.kind==='runway') return '安全跑道第 '+(to.idx+1)+' 格';
    return to.kind==='track'?'外圈 #'+to.idx:to.kind==='home'?'家路第 '+(to.idx+1)+' 格':'終點';
  }
  function preview(move,source){
    if(!el('trial').checked) return false;
    clear();
    pending={move,source};
    const to=move.to;
    const dest=destination(to);
    app.clearGhostPath();
    const victims=(move.capture?.captured||[]).map(c=>teams[c.color]);
    const hit=victims.length?' · '+[...new Set(victims)].join('、')+' 共 '+victims.length+' 架返基地':'';
    el('forecast').textContent=(move.pieceIndex+1)+' 號 · '+app.describeMove(move)+' → '+dest+hit;
    el('choice').hidden=false;
    const options=app.state.legalMoves.filter(m=>m.pieceIndex===move.pieceIndex);
    document.querySelectorAll('#movables button').forEach(b=>{
      b.setAttribute('aria-pressed',String(+b.dataset.piece===move.pieceIndex && +b.dataset.option===options.indexOf(move)));
    });
    route(move,app.currentPlayer().color,false);
    el('choice').scrollIntoView({block:'nearest'});
    if(source==='keyboard') el('confirm-flight').focus({preventScroll:true});
    return true;
  }
  function svg(tag,attrs){
    const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
    for(const [k,v] of Object.entries(attrs)) node.setAttribute(k,v);
    el('route').append(node);
    return node;
  }
  function route(move,color,replay){
    const coords=app.previewPath(color,move);
    if(move.to?.kind==='runway' && move.kind==='takeoff' && !replay){
      const last=coords.at(-1);
      svg('circle',{cx:last.x,cy:last.y,r:26,fill:'none',stroke:'white','stroke-width':5});
      return;
    }
    if(coords.length<2) return;
    const d='M'+coords.map(p=>p.x+' '+p.y).join(' L');
    const ink='#08172c', glow=colors[color];
    const stroke={d,fill:'none','stroke-linejoin':'round','stroke-linecap':'round'};
    svg('path',{...stroke,stroke:ink,'stroke-width':17});
    const line=svg('path',{...stroke,stroke:'#fff','stroke-width':8,'stroke-dasharray':'10 15'});
    const last=coords.at(-1);
    for(const [r,edge,width] of [[30,ink,11],[30,glow,6],[20,'white',4]]){
      svg('circle',{cx:last.x,cy:last.y,r,fill:'none',stroke:edge,'stroke-width':width});
    }
    if(!replay || reduced()) return;
    const plane=svg('path',{d:'M34 0 Q32 -6 17 -6 L8 -6 L-11 -30 H-19 L-10 -6 L-23 -4 L-29 -12 H-34 L-31 0 L-34 12 H-29 L-23 4 L-10 6 L-19 30 H-11 L8 6 L17 6 Q32 6 34 0Z',fill:glow,stroke:ink,'stroke-width':4});
    const length=line.getTotalLength(),start=performance.now();
    function fly(t){
      const f=Math.max(0,Math.min(1,(t-start)/1450));
      const p=line.getPointAtLength(f*length),q=line.getPointAtLength(f*length-1);
      plane.setAttribute('transform','translate('+p.x+' '+p.y+') rotate('+Math.atan2(p.y-q.y,p.x-q.x)*180/Math.PI+')');
      if(f<1) frame=requestAnimationFrame(fly);
    }
    fly(start);
  }
  function play(move,automatic=false){
    if(!move || app.state.animating) return;
    clear();
    route(move,move.player.color,true);
    const label=el('replay-label');
    label.hidden=false;
    label.textContent='▶ 重播　'+move.player.name+' · '+(move.pieceIndex+1)+' 號　'+move.description;
    if(!automatic) el('route').parentElement.scrollIntoView({block:'nearest'});
    endTimer=setTimeout(stop,automatic?2100:3400);
  }
  function record(move,win){
    const state=app.state,book=state.journal??=empty(),m=state.lastMoveSummary;
    const stats=book.stats[m.player.id]??={moves:0,hits:0,longest:0,chain:0};
    const boosts=(move.events||[]).filter(e=>['jump','flight','portal'].includes(e.type));
    stats.moves++;
    stats.hits+=m.captured.length;
    stats.chain=Math.max(stats.chain,boosts.length);
    // A jump's span counts outer-track cells, independent of the animation's waypoints.
    for(const e of boosts) if(e.type!=='portal') stats.longest=Math.max(stats.longest,(e.to-e.from+52)%52);
    const landed=id=>state.pieces[id].filter(pc=>pc.pos.kind==='finished').length;
    const leader=Math.max(...state.players.map(p=>landed(p.id)));
    for(const p of state.players){
      const row=book.stats[p.id]??={moves:0,hits:0,longest:0,chain:0};
      if(landed(p.id)<leader) row.trailed=true;
    }
    if(win) book.win=m;
    if(win || boosts.length || m.captured.length || move.to.kind==='finished'){
      book.clips.unshift(m);
      book.clips.length=Math.min(book.clips.length,8);
      if(!win && el('auto-replay').checked && !reduced()) play(m,true);
    }
    refresh();
  }
  function refresh(){
    const book=app.state.journal||empty();
    el('passes').hidden=!app.state.winner;
    el('moments').disabled=!book.clips.length;
    el('moments').textContent='精彩重播（'+book.clips.length+'）';
    const list=el('clips');
    if(!book.clips.length) list.hidden=true;
    el('moments').setAttribute('aria-expanded',String(!list.hidden));
    list.replaceChildren(...book.clips.map(m=>{
      const b=document.createElement('button');
      b.type='button';b.className='btn';
      b.style.borderLeft='4px solid var(--'+m.player.color+')';
      b.textContent='▶ '+m.player.name+' · '+(m.pieceIndex+1)+' 號　'+m.description;
      b.onclick=()=>play(m);
      return b;
    }));
  }
  function tickets(){
    const s=app.state;
    el('passenger').replaceChildren(...s.players.map(p=>new Option(p.name+' · '+teams[p.color],p.id)));
    el('passenger').value=s.winner;
    el('replay-win').hidden=!s.journal?.win;
    const win=s.journal?.win;
    const strip=el('winning-route');
    strip.hidden=!win || reduced() || !el('auto-replay').checked;
    if(!strip.hidden){
      const pts=app.resolveMovePath(win.player.color,win,win.pieceIndex);
      const xs=pts.map(p=>p.x),ys=pts.map(p=>p.y);
      const left=Math.min(...xs),top=Math.min(...ys);
      const scale=Math.min(160/Math.max(1,Math.max(...xs)-left),66/Math.max(1,Math.max(...ys)-top));
      const d=pts.map(p=>[22+(p.x-left)*scale,19+(p.y-top)*scale].join(' ')).join(' L');
      const track=el('finish-line');
      track.setAttribute('d','M'+d);
      track.style.stroke=colors[win.player.color];
      const dot=el('finish-dot');
      dot.style.fill=colors[win.player.color];
      const length=track.getTotalLength();
      const begin=performance.now();
      function step(t){
        const f=Math.max(0,Math.min(1,(t-begin)/1500));
        const xy=track.getPointAtLength(length*f);
        dot.setAttribute('cx',xy.x);dot.setAttribute('cy',xy.y);
        if(f<1 && el('dialog-victory').open) requestAnimationFrame(step);
      }
      requestAnimationFrame(step);
      el('win-text').textContent=(s.journal.stats[win.player.id]?.trailed?'反勝':'致勝')+'一手 · '+(win.pieceIndex+1)+' 號機';
    }
    drawTicket();
  }
  function drawTicket(){
    const s=app.state,book=s.journal||empty();
    const p=s.players.find(p=>p.id===el('passenger').value);
    if(!p) return;
    const canvas=el('ticket'),c=canvas.getContext('2d');
    const counts=book.stats[p.id]||{};
    const top=Math.max(...Object.values(book.stats).map(v=>v.hits),0);
    const rank=s.finishOrder.indexOf(p.id)+1;
    const landed=s.pieces[p.id].filter(pc=>pc.pos.kind==='finished').length;
    const name=el('private-pass').checked?teams[p.color]:p.name;
    const result=rank?'第 '+rank+' 名':'已抵達 '+landed+'/4';
    const badge=rank===1 && counts.trailed?'反勝冠軍':top && counts.hits===top?'撞機王':rank===1?'冠軍':teams[p.color];
    const accent=colors[p.color],ink='#102749';
    const write=(str,x,y,size,color=ink,width=900)=>{
      c.fillStyle=color;c.font='bold '+size+'px system-ui,sans-serif';
      c.fillText(str,x,y,width);
    };
    c.fillStyle='#eff7ff';c.fillRect(0,0,1000,660);
    c.fillStyle=ink;c.fillRect(0,0,1000,122);
    write('✈  SKYBOUND',45,80,52,accent);
    write('登 機 證   /   '+p.id,640,77,38,'white');
    write(name,45,226,67,ink,590);
    write(result,680,221,49,ink,280);
    write(teams[p.color]+'   /   '+(p.type==='ai'?'AI':'玩家'),48,292,35,'#42617c');
    c.fillStyle=accent;c.fillRect(680,246,265,62);
    write(badge,712,291,36);
    c.strokeStyle='#8eabc6';c.lineWidth=3;c.setLineDash([13,11]);c.beginPath();c.moveTo(0,350);c.lineTo(1000,350);c.stroke();
    const fields=[['行棋',counts.moves||0],['撞機',counts.hits||0],['最遠跳格',(counts.longest||0)+' 格'],['最多連跳',counts.chain||0]];
    fields.forEach(([key,v],i)=>{write(key,46+i*242,423,36,'#42617c');write(v,46+i*242,509,55,ink,205);});
    c.fillStyle=ink;c.fillRect(0,554,1000,106);
    write(book.partial?'載入舊檔後統計':'天際飛行棋   /   FLIGHT LOG',44,623,35,'white');
    const plane=new Path2D('M30 0 Q29 -5 16 -5 L7 -5 L-10 -26 H-17 L-8 -5 L-22 -4 L-27 -11 H-30 L-28 0 L-30 11 H-27 L-22 4 L-8 5 L-17 26 H-10 L7 5 L16 5 Q29 5 30 0Z');
    for(let i=0;i<4;i++){
      c.save();
      c.translate(680+i*77,608);
      c.rotate(-Math.PI/5);
      c.fillStyle=i<landed?accent:'#526986';
      c.fill(plane);
      c.restore();
    }
    canvas.setAttribute('aria-label',[name,result,badge,...fields.map(f=>f.join(' '))].join('，'));
  }
  return {init,empty,destination,preview,cancel,clear,key,play,record,refresh,tickets};
})();
