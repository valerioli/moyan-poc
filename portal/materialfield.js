/* Local, procedural membrane illustration. The host owns the canvas CSS size. */
(() => {
  'use strict';
  const live = new WeakMap();
  const {sin, cos, PI} = Math;
  const clamp = x => Math.max(0, Math.min(1,x));
  const smooth = x => { x=clamp(x); return x*x*(3-2*x); };
  const noop = () => {};
  const palettes = [
    ['#467df7','#746aeb','#babafa','#69c5ed','#7f82ef','#baadff','#7295f2','#7386ee'],
    ['#2554e4','#2d78ed','#68e9f9','#3477e7','#224bc9','#46abf6','#405eff','#4979db'],
    ['#184bdc','#168efd','#64f3eb','#0aaacb','#004ccc','#306bfb','#4ce3d4','#1853db']
  ];
  function mount(canvas) {
    if (!canvas?.getContext) return noop;
    live.get(canvas)?.();
    const ctx=canvas.getContext('2d',{alpha:false});
    if (!ctx) return noop;
    const reduced=matchMedia('(prefers-reduced-motion: reduce)');
    let w=0,h=0,dpr=1, frame=0, last=0, time=0, visible=false, disposed=false, dirty=true;
    let pointerX=.5,pointerY=.5,hover=0,pressure=0,split=0,goal=0;
    let level=0, slow=0;
    let nx,ny,xs,ys,columns,rows,sheets;
    const ptr={passive:true};
    const drops=Array.from({length:45},(_,n)=>({
      x: .055 + ((n*.618034)%1)*.89, y:.09 + ((n*.414214+.3)%1)*.82,
      phase:(.16+n*.754878)%1, speed:.039+.024*(n%4)/3, size: n%6===0?4.7:n%4===0?2.72:1.32
    }));
    function resize() {
      if(disposed)return;
      const b=canvas.getBoundingClientRect();
      if (!b.width||!b.height) {w=h=0; return;}
      const quality=reduced.matches?0:level;
      const limit=reduced.matches ? 2050 : [1460,990,750][quality];
      const grid=b.width<480?92:quality===2?112:144;
      const scale=Math.min(2,window.devicePixelRatio||1,limit/b.width,(limit*.6)/b.height);
      if (w===b.width&&h===b.height&&scale===dpr&&nx===grid) return;
      w=b.width; h=b.height; dpr=scale;
      canvas.width=Math.max(1,Math.round(w*dpr));
      canvas.height=Math.max(1,Math.round(h*dpr));
      ctx.setTransform(canvas.width/700,0,0,canvas.height/315,0,0);
      nx=grid; ny=w<480?38:quality===2?48:58;
      const count=(nx+1)*(ny+1);
      sheets=palettes.map(()=>[new Float32Array(count),new Float32Array(count)]);
      columns=Array.from({length:nx+1},(_,i)=>i/nx);
      rows=Array.from({length:ny+1},(_,i)=>i/ny);
      scroll(); dirty=true; wake();
    }
    function scroll() {
      const y=Math.max(window.scrollY,document.scrollingElement?.scrollTop||0);
      goal=smooth(y/Math.max(150,Math.min(innerHeight*.44,h*.98)));
    }
    function onPointer(e) {
      if(e.pointerType==='touch'||reduced.matches||!visible)return;
      const b=canvas.getBoundingClientRect();
      pointerX=(e.clientX-b.left)/b.width;pointerY=(e.clientY-b.top)/b.height;
      hover=1;
    }
    function resetPointer(){hover=0}
    function wake(){
      if (!disposed&&visible&&!document.hidden&&w&&h&&!frame&&(dirty||!reduced.matches))
        frame=requestAnimationFrame(tick);
    }
    function refresh(){
      if(disposed) return;
      if(frame)cancelAnimationFrame(frame);
      last=frame=0;dirty=true;
      if(visible&&!document.hidden)resize();
      wake();
    }
    function tick(now){
      frame=0;
      if(disposed||!visible||!w||!h||document.hidden)return;
      if(!canvas.isConnected){dispose();return}
      if (!last||now-last>=1000/(w<480?24:30)-1.5||dirty) {
        const dt=last?Math.min(.08,(now-last)*.001):0;
        if(reduced.matches){
          pressure=0; split=.18; time=0;
        } else {
          // Preserve a crisp first frame; only simplify under sustained raster load.
          if (last&&level<2) {
            slow=dt>.059 ? slow+1 : Math.max(0,slow-1);
            if(slow>=8){level++;slow=0;resize()}
          }
          split=last?goal+(split-goal)*Math.exp(-dt*9):goal;
          pressure=hover+(pressure-hover)*Math.exp(-dt*6);
          time+=dt;
        }
        draw();dirty=false;last=now;
      }
      wake();
    }

    // Displace three sheets in object space, then project the same mesh for
    // the surface, woven lines, edge highlights and particle depth testing.
    function mesh(layer) {
      [xs,ys]=sheets[layer];
      const z=layer-1;
      const a=time*.48, b=time*.29;
      const offset=z*(.018+split*.031);
      const lift=-z*(.076+.102*split);
      const pitch= .345-.067*split;
      const deep=.8*cos(b)-.5;
      const skim=.83*sin(a)-z*.7;
      let k=0;
      for(let j=0;j<=ny;j++){
        const v=rows[j]-.5;
        const f=1+.119*v+.014*z;
        const sway=.39*sin(1.4*v+b)+.19*cos(2.8*v-a);
        const bend=.021*sin(4.6*v+a*.78+z*.2);
        for(let i=0;i<=nx;i++,k++) {
          const u=columns[i];
          const carrier=u*8.62-.42 + .95*v + sway + z*(.07+.105*split);
          const low=.124*sin(carrier);
          const high=.032*sin(13.1*u-2.65*v+deep);
          const ripple=.008*sin(20*u+3.8*v+skim);
          const x=.466+(.765*(u-.5)+.157*v+offset)*f*.89;
          let y=.5+(.11*(.5-u)+pitch*v+lift-low-high-ripple+bend)*f*(.95-.12*split);
          if(pressure>.01){
            const dx=x-pointerX,dy=y-pointerY;
            const r=dx*dx*58+dy*dy*12;
            if(r<5)y+=pressure*.048*Math.exp(-r)*(1-r*.55)*smooth(7*(1-y));
          }
          xs[k]=x*700;ys[k]=y*315;
        }
      }
    }
    function gradient(layer) {
      const colors=palettes[layer];
      const g=ctx.createLinearGradient(60,160,620,90);
      const drift=.03*sin(time*.34+layer*.45);
      for(let i=0;i<colors.length;i++)g.addColorStop(i/7+(i&&i<7?drift:0),colors[i]);
      return g;
    }
    function path(start,stride,count){
      ctx.moveTo(xs[start],ys[start]);
      for(let n=0;n<count;n++){
        start+=stride;
        ctx.lineTo(xs[start],ys[start]);
      }
    }
    function line(color,opacity,width) {
      ctx.lineWidth=width;
      ctx.strokeStyle=color;
      ctx.globalAlpha=opacity;
      ctx.stroke();
    }
    function edgeLight(layer) {
      const m=ctx.createLinearGradient(32,0,665,0);
      const p=.046*sin(.62*time+layer*.24);
      const k=.046*cos(.39*time+layer*.31);
      for (const [x,alpha] of [[0,0],[.125+p,.1],[.215+p,.74],[.227+p,1],[.29+p,.09],[.48,.24],
            [.665+k,.35],[.727+k,1],[.75+k,.86],[.88+k,.02],[1,0]]) {
        m.addColorStop(x,'rgba(255,255,255,'+alpha+')');
      }
      return m;
    }
    function surface(layer) {
      [xs,ys]=sheets[layer];
      const color=gradient(layer), stride=nx+1, front=ny*stride;
      ctx.beginPath();
      path(0,1,nx);
      for(let i=1;i<=ny;i++)ctx.lineTo(xs[i*stride+nx],ys[i*stride+nx]);
      for(let i=nx-1;i>=0;i--)ctx.lineTo(xs[front+i],ys[front+i]);
      for(let i=ny-1;i>0;i--)ctx.lineTo(xs[i*stride],ys[i*stride]);
      ctx.closePath();
      ctx.globalAlpha=[.21,.20,.28][layer];
      ctx.fillStyle=color;ctx.fill();
      line(color,.67,1.12);
      const glaze=ctx.createLinearGradient(30,170,612,10);
      const shift=.038*sin(time*.4+layer*.38);
      for (const [p,alpha] of [[0,0],[.15,.1],[.245,.78],[.26,.92],[.32,.12],[.36,.52],[.405,.03],[.65,.1],[.79,.79],[.815,.25],[.84,.66],[.9,.05],[1,0]])
        glaze.addColorStop(p+(p>0&&p<1?shift:0),'rgba(255,255,255,'+alpha+')');
      ctx.globalAlpha=.94;
      ctx.fillStyle=glaze;ctx.fill();

      ctx.beginPath();
      for(let i=1;i<nx;i++)path(i,stride*2,ny/2);
      line(color,.42,.56);
      ctx.beginPath();
      for(let i=3;i<nx;i+=4)path(i,stride*2,ny/2);
      line('#fff',.42,.48);
      // Batch adjacent weft strands to limit paint calls on software canvases.
      for(let j=0;j<=ny;j+=4){
        const v=(j+1.5)/ny;
        const shine=sin(13*v+layer*1.9+time*.36);
        ctx.beginPath();
        for(let k=j;k<=Math.min(ny,j+3);k++)path(k*stride,2,nx/2);
        line(color,.42+.18*shine+.3*v*v,.62+.24*shine+.31*v);
      }
      ctx.beginPath();
      for(let j=3;j<=ny;j+=7)path(j*stride,2,nx/2);
      line('#fff',.45,.4);
      const light=edgeLight(layer);
      ctx.beginPath();
      for(let j=2;j<ny-1;j+=4)path(j*stride,2,nx/2);
      line(light,.7,.72);

      // A narrow optical edge catches the light on each cut face.
      ctx.beginPath();
      path(front,1,nx);path(0,stride,ny);path(nx,stride,ny);
      line(color,.2,4.5);line(color,.93,1.6);line(light,.84,.92);
      ctx.beginPath();
      path(front-stride,1,nx);path(1,stride,ny);path(nx-1,stride,ny);
      line('#fff',.9,.85);line(light,.86,2.24);
      ctx.beginPath();path(0,1,nx);line('#fff',.8,.73);
    }
    function sample(grid,i,fx,fy) {
      const j=i+nx+1;
      return ((1-fx)*grid[i]+fx*grid[i+1])*(1-fy)+((1-fx)*grid[j]+fx*grid[j+1])*fy;
    }
    function particles(slice) {
      const gap=.076+.102*split;
      for(let n=0;n<drops.length;n++) {
        const d=drops[n],phase=(d.phase+d.speed*time)%1;
        const height=(.255+gap)*(1-2*phase);
        const depth=height>gap?3:height>0?2:height>-gap?1:0;
        if(slice!==depth)continue;
        const u=d.x+.009*sin(time*.6+n),v=d.y-.5;
        const col=u*nx,row=d.y*ny;
        const ix=Math.floor(col),iy=Math.floor(row), k=iy*(nx+1)+ix;
        const fx=col-ix,fy=row-iy;
        const lo=Math.max(0,slice-1),hi=Math.min(2,slice);
        const blend=clamp(1+height/gap-lo);
        const x=sample(sheets[lo][0],k,fx,fy)*(1-blend)+sample(sheets[hi][0],k,fx,fy)*blend;
        const y=sample(sheets[lo][1],k,fx,fy)*(1-blend)+sample(sheets[hi][1],k,fx,fy)*blend
          -(height-(lo+blend-1)*gap)*315*(1+.119*v);
        const r=d.size*(1+v*.48)*Math.min(1.37,Math.max(1,600/w));
        ctx.globalAlpha=.94*smooth(Math.min(phase,1-phase)*12)*smooth(Math.min(y,315-y)/18);
        const light=ctx.createRadialGradient(x-.36*r,y-.38*r,0,x,y,r);
        light.addColorStop(0,'#ffffff');
        light.addColorStop(.32,n%2?'#bffaff':'#c7deff');
        light.addColorStop(.8,n%2?'#43bfd8':'#5f9cf6');
        light.addColorStop(1,n%2?'#279dbb':'#3e6ddb');
        ctx.fillStyle=light;ctx.beginPath();ctx.arc(x,y,r,0,2*PI);ctx.fill();
      }
    }
    function draw() {
      ctx.globalAlpha=1;ctx.fillStyle='#f6f8fa';ctx.fillRect(0,0,700,315);
      ctx.save();
      ctx.translate(342,253);ctx.rotate(-.076);ctx.scale(1,.178);
      const shade=ctx.createRadialGradient(0,0,0,0,0,309);
      shade.addColorStop(0,'rgba(56,111,210,.13)');shade.addColorStop(1,'rgba(90,142,228,0)');
      ctx.fillStyle=shade;ctx.fillRect(-310,-310,620,620);ctx.restore();
      ctx.lineJoin='bevel';ctx.lineCap='butt';
      for(let i=0;i<3;i++)mesh(i);
      particles(0);
      for(let i=0;i<3;i++){surface(i);particles(i+1)}
    }

    const size=new ResizeObserver(resize);
    const visibility=new IntersectionObserver(entries=>{
      visible=entries[entries.length-1].isIntersecting;
      refresh();
    });
    const observer=new MutationObserver(()=>{if(!canvas.isConnected)dispose()});
    function dispose(){
      if(disposed)return;
      disposed=true;
      cancelAnimationFrame(frame);
      size.disconnect();visibility.disconnect();observer.disconnect();
      document.removeEventListener('visibilitychange',refresh);
      window.removeEventListener('scroll',scroll);
      window.removeEventListener('resize',resize);
      canvas.removeEventListener('pointermove',onPointer);
      canvas.removeEventListener('pointerleave',resetPointer);
      reduced.removeEventListener('change',refresh);
      live.delete(canvas);
    }
    size.observe(canvas);visibility.observe(canvas);
    // A detached static canvas would otherwise have no animation tick to clean it up.
    observer.observe(document.documentElement,{childList:true,subtree:true});
    document.addEventListener('visibilitychange',refresh);
    window.addEventListener('scroll',scroll,ptr);
    window.addEventListener('resize',resize,ptr);
    canvas.addEventListener('pointermove',onPointer,ptr);
    canvas.addEventListener('pointerleave',resetPointer,ptr);
    reduced.addEventListener('change',refresh);
    live.set(canvas,dispose);
    resize();
    return dispose;
  }
  window.MembraneField={mount};
})();
