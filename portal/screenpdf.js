/* Local A4 report writer. No network, remote fonts, markup or third-party runtime.
 * The visible page is a high-resolution browser rendering; a matching Unicode
 * layer keeps project terms searchable even on devices without Chinese fonts.
 */
(() => {
  'use strict';
  const W=595.28, H=841.89, L=43, R=W-L, WIDTH=R-L, TOP=76, BOTTOM=777;
  const ink='#152f4a', blue='#164c98', muted='#405a72', pale='#d4dfe8';
  const number=v=>Number(v.toFixed(3)).toString();
  const enc=new TextEncoder();
  const bytes=s=>enc.encode(s);
  const hex=(n,len)=>n.toString(16).toUpperCase().padStart(len,'0');
  function utf16(s) {
    let result='';
    for(let i=0;i<s.length;i++)result+=hex(s.charCodeAt(i),4);
    return result;
  }
  const text=value=>String(value??'').replace(/\r\n?/g,'\n').replace(/\t/g,'    ')
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F\u202A-\u202E\u2066-\u2069]/g,'').trim();
  const font=(size,bold)=> (bold?'600 ':'400 ')+size+'px "Microsoft YaHei","PingFang SC","Noto Sans CJK SC","Source Han Sans SC",Arial,sans-serif';
  const choice=(zh,en)=>document.documentElement.lang.toLowerCase().startsWith('en')?en:zh;
  function source(value) {
    if(typeof value!=='string'||value.length>8192||!/^\s*https:\/\//i.test(value)||/[\u0000-\u001F\u007F\\]/.test(value))return null;
    try{
      const url=new URL(value);
      if(url.protocol!=='https:'||url.username||url.password||!url.hostname)return null;
      return url;
    }catch{return null;}
  }

  class Writer {
    constructor(){this.parts=[bytes('%PDF-1.7\n%'),Uint8Array.of(0xE2,0xE3,0xCF,0xD3,10)];this.offset=15;this.ids=[0];}
    reserve(){this.ids.push(null);return this.ids.length-1;}
    push(data){const array=typeof data==='string'?bytes(data):data;this.parts.push(array);this.offset+=array.byteLength;}
    object(id,def,stream){
      this.ids[id]=this.offset;
      this.push(id+' 0 obj\n');
      if(stream!==undefined){
        const body=typeof stream==='string'?bytes(stream):stream;
        this.push('<< '+def+' /Length '+body.byteLength+' >>\nstream\n');
        this.push(body);this.push('\nendstream');
      }else this.push(def);
      this.push('\nendobj\n');
    }
    add(def,stream){const id=this.reserve();this.object(id,def,stream);return id;}
    finish(root,info){
      const start=this.offset;
      let xref='xref\n0 '+this.ids.length+'\n0000000000 65535 f \n';
      for(const off of this.ids.slice(1)){
        if(off==null)throw Error('Incomplete PDF');
        xref+=String(off).padStart(10,'0')+' 00000 n \n';
      }
      this.push(xref+'trailer\n<< /Size '+this.ids.length+' /Root '+root+' 0 R /Info '+info+' 0 R >>\nstartxref\n'+start+'\n%%EOF\n');
      return new Blob(this.parts,{type:'application/pdf'});
    }
  }

  // Blank Type 3 glyphs carry ToUnicode maps. Their positions coincide with
  // the printed text. The visible font does not need to be redistributed.
  function unicodeLayer(writer,pages) {
    const codes=new Map();
    for(const page of pages)for(const line of page.lines)for(const ch of line.s) {
      if(!codes.has(ch))codes.set(ch,codes.size);
    }
    const blank=writer.add('','1000 0 d0\n'), chars=[...codes.keys()];
    let resources='';
    for(let i=0;i<chars.length;i+=220) {
      const part=chars.slice(i,i+220), idx=i/220;
      const entries=part.map((c,j)=>'<'+hex(j+1,2)+'> <'+utf16(c)+'>');
      let cmap='/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n'+
        '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n'+
        '/CMapName /Membrane'+idx+' def\n/CMapType 2 def\n1 begincodespacerange\n<00> <FF>\nendcodespacerange\n';
      for(let j=0;j<entries.length;j+=100){
        const block=entries.slice(j,j+100);
        cmap+=block.length+' beginbfchar\n'+block.join('\n')+'\nendbfchar\n';
      }
      cmap+='endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n';
      const toUnicode=writer.add('',cmap);
      const names=part.map((_,j)=>'/g'+(j+1));
      const id=writer.add('<< /Type /Font /Subtype /Type3 /Name /F'+idx+
        ' /FontBBox [0 -220 1000 880] /FontMatrix [0.001 0 0 0.001 0 0] /FirstChar 1 /LastChar '+part.length+
        ' /Widths ['+part.map(()=>1000).join(' ')+'] /Encoding << /Type /Encoding /Differences [1 '+names.join(' ')+'] >>'+
        ' /CharProcs << '+names.map(n=>n+' '+blank+' 0 R').join(' ')+' >> /Resources << >> /ToUnicode '+toUnicode+' 0 R >>');
      resources+='/F'+idx+' '+id+' 0 R ';
    }
    return {resources, run(line,ctx){
      let pos=line.x, content='', start=0;
      const chars=Array.from(line.s);
      while(start<chars.length){
        const idx=Math.floor(codes.get(chars[start])/220);
        let end=start,q='';
        while(end<chars.length && Math.floor(codes.get(chars[end])/220)===idx) {
          q+=hex(codes.get(chars[end])%220+1,2);
          end++;
        }
        const w=ctx.measureText(chars.slice(start,end).join('')).width;
        const scale=w/((end-start)*line.size);
        if(scale>0)content+='/F'+idx+' '+line.size+' Tf '+number(scale)+' 0 0 1 '+number(pos)+' '+number(H-line.y)+' Tm <'+q+'> Tj\n';
        pos+=w;start=end;
      }
      return content;
    }};
  }

  function layout(data,ctx){
    const pages=[];
    let pg,y;
    const measure=s=>ctx.measureText(s).width;
    const closing=/^[、。，；：！？）］》」』】’”%％,.:;!?)\]]/u;
    const opener=/[（［《「『【‘“(\[]$/u;
    function wrap(s,size,bold,max=WIDTH){
      ctx.font=font(size,bold);
      const output=[];
      for(const block of s.split('\n')){
        if(!block){output.push('');continue;}
        const start=output.length;
        let row='';
        const units=block.match(/[+-]?\d+(?:[.,:/-]\d+)*(?: ?(?:°[CF]|[kM]?Pa|[mμµn]?m|kg|mL|MPa|kWh|mg|%|％|万元|微米|公斤))?|[a-zA-Z][a-zA-Z0-9_'-]*|\s+|[^\s]\p{M}*/gu)||[];
        for(let unit of units){
          if(!row)unit=unit.trimStart();
          if(measure(row+unit)<=max){row+=unit;continue;}
          let carry='';
          if(row&&(closing.test(unit)||opener.test(row))){
            const chars=Array.from(row);
            carry=chars.pop();row=chars.join('');
          }
          if(row.trim())output.push(row.trimEnd());
          row=carry;
          for(const c of unit.trimStart()){
            if(row&&measure(row+c)>max){output.push(row);row='';}
            row+=c;
          }
        }
        if(output.length>start&&measure(row)<size*6){
          const prev=output.at(-1);
          const breaks=Array.from(prev.matchAll(/[，、。！？；,; ]/g)).map(m=>m.index+1).reverse();
          const split=breaks.find(i=>measure(prev.slice(i).trim()+row)>=size*6 &&
            measure(prev.slice(0,i))>=max*.52 && measure(prev.slice(i)+row)<=max);
          if(split){
            output[output.length-1]=prev.slice(0,split).trimEnd();
            row=prev.slice(split).trimStart()+row;
          }
        }
        output.push(row.trimEnd());
      }
      return output;
    }
    function shorten(s,max,size,bold=false){
      ctx.font=font(size,bold);
      const chars=Array.from(s.replace(/\s+/g,' ').slice(0,240));
      while(chars.length&&measure(chars.join('')+'…')>max)chars.pop();
      return chars.join('')+(chars.length<Array.from(s).length?'…':'');
    }
    const line=(s,x,y,size,color=ink,bold=false)=>{if(s)pg.lines.push({s,x,y,size,color,bold});};
    const rule=(at,from=L,to=R,color=pale,width=.55)=>pg.rules.push({at,from,to,color,width});
    function next(){
      if(pages.length>=180)throw Error(choice('报告过长，请减少章节或分批导出。','Export fewer sections at a time.'));
      pg={lines:[],rules:[],links:[]};pages.push(pg);
      line('膜研',L+24,42,12,ink,true);line('MEMBRANE',L+55,41.5,9,muted,true);
      const echo=shorten(data.title,WIDTH-153,9);
      line(echo,R-measure(echo),41,9,muted);
      rule(55,L,R,'#adc1d4',.7);
      y=TOP;
    }
    const fit=h=>{if(y+h>BOTTOM)next();};
    function write(lines,size,step,color,bold=false){
      for(const s of lines){fit(step);line(s,L,y+size,size,color,bold);y+=step;}
    }
    next();
    write(wrap(data.title,22,true),22,30,ink,true);
    if(data.subtitle){
      y+=8;
      write(wrap(data.subtitle,10.5,false),10.5,17,muted);
    }
    y+=14;
    for(const section of data.sections){
      const title=wrap(section.title,14,true,WIDTH-34);
      const rows=section.rows;
      const heading=title.length*20+22;
      if(y+heading+(rows.length?40:0)>BOTTOM)next();
      const ordinal=String(section.position).padStart(2,'0');
      line(ordinal,L,y+14,11,blue,true);
      for(const s of title){fit(20);line(s,L+34,y+14,14,ink,true);y+=20;}
      y+=6;rule(y,L,R,'#a8bece',.75);y+=10;
      for(let ri=0;ri<rows.length;ri++){
        const {text:s,url}=rows[ri];
        const lines=s?wrap(s,11,false):[];
        const room=lines.length*17.75+(url?20:0)+12;
        // Keep paragraphs together if short; avoid orphaned links and single
        // lines at the beginning/end of a split paragraph.
        if(ri&&room<175&&room+y>BOTTOM)next();
        if(ri&&y>TOP){rule(y-6);y+=3;}
        for(let li=0;li<lines.length;li++){
          const left=lines.length-li;
          const keep=left<=2?17.75*left+(url?20:0):li?17.75:35.5;
          if(y+keep>BOTTOM){
            next();
            line(shorten(section.title,WIDTH-80,10,true)+choice('  ·  续','  ·  continued'),L,y+10,10,blue,true);
            y+=24;
          }
          line(lines[li],L,y+11,11,ink);y+=17.75;
        }
        if(url){
          fit(20);
          const caption=choice('查看来源','View source')+'   '+shorten(url.host,WIDTH-95,9.5);
          const end=L+measure(caption);
          line(caption,L,y+11,9.5,blue);
          rule(y+13,L,end,'#608aba',.4);
          pg.links.push({url:url.href,x:L,y,w:end-L+15,h:16});
          y+=20;
        }
        y+=12;
      }
      y+=9;
    }
    pages.forEach((page,i)=>{
      pg=page;rule(792);
      if(pg.links.length)line(choice('点击蓝色来源链接，核对原文。','Open a blue source link to check the original.'),L,810,9,muted);
      const pageLabel=choice('第 '+(i+1)+' 页  /  共 '+pages.length+' 页','Page '+(i+1)+' of '+pages.length);
      ctx.font=font(9.5,false);
      line(pageLabel,R-measure(pageLabel),810,9.5,muted);
    });
    return pages;
  }
  function prepare(input) {
    if(!input||!Array.isArray(input.sections))throw TypeError('Expected an array of sections.');
    const title=text(input.title)||choice('项目初筛报告','Project screening report');
    const subtitle=text(input.subtitle);
    let chars=title.length+subtitle.length;
    const sections=[];
    for(const s of input.sections){
      const rows=[];
      for(const item of s?.rows||[]){
        const content=text(item?.text),url=source(item?.url);
        if(!content&&!url)continue;
        chars+=content.length+(url?.href.length||0);
        rows.push({text:content,url});
      }
      const label=text(s?.title);
      chars+=label.length;
      if(label||rows.length)sections.push({title:label,rows,position:sections.length+1});
    }
    if(chars>500000)throw Error(choice('报告过长，请分批导出。','Export fewer sections at a time.'));
    return {title,subtitle,sections};
  }
  async function create(input) {
    const data=prepare(input);
    const canvas=document.createElement('canvas');
    canvas.width=Math.ceil(W*3);canvas.height=Math.ceil(H*3);
    const ctx=canvas.getContext('2d',{alpha:false});
    if(!ctx)throw Error('Canvas unavailable');
    ctx.scale(canvas.width/W,canvas.height/H);
    const pages=layout(data,ctx);
    const pdf=new Writer(),root=pdf.reserve(),tree=pdf.reserve();
    const info=pdf.add('<< /Title <FEFF'+utf16(data.title)+'> /Creator (Membrane) >>');
    const fonts=unicodeLayer(pdf,pages);
    const ids=[];
    for(const page of pages){
      ctx.fillStyle='#FFFFFF';ctx.fillRect(0,0,W,H);
      function path(points,color,w=0){
        ctx.beginPath();
        for(const [x,y] of points)ctx.lineTo(x,y);
        if(w){ctx.strokeStyle=color;ctx.lineWidth=w;ctx.stroke();}
        else{ctx.fillStyle=color;ctx.fill();}
      }
      ['#164aa1','#2c79ce','#55c5de'].forEach((color,i)=>{
        const y=43-i*3.55;
        path([[L,y-2],[L+8.5,y-6],[L+17,y-2],[L+8.5,y+2]],color);
      });
      for(const r of page.rules)path([[r.from,r.at],[r.to,r.at]],r.color,r.width);
      let content='q '+W+' 0 0 '+H+' 0 0 cm /PageImage Do Q\nBT 3 Tr\n';
      for(const l of page.lines){
        ctx.fillStyle=l.color;ctx.font=font(l.size,l.bold);ctx.fillText(l.s,l.x,l.y);
        content+=fonts.run(l,ctx);
      }
      content+='ET\n';
      const annotations=[];
      for(const link of page.links){
        const {x,y,w,h}=link,right=x+w-5;
        path([[right-6,y+11],[right,y+5],[right-5,y+5]],blue,.85);
        path([[right,y+5],[right,y+10]],blue,.85);
        const rect=[x,H-y-h,x+w,H-y].map(number).join(' ');
        const uri=Array.from(bytes(link.url),b=>hex(b,2)).join('');
        annotations.push(pdf.add('<< /Type /Annot /Subtype /Link /Rect ['+rect+'] /Border [0 0 0] /A << /S /URI /URI <'+uri+'> >> >>')+' 0 R');
      }
      const image=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.94));
      if(!image||image.type!=='image/jpeg')throw Error(choice('页面生成失败，请重试。','Could not render this page. Please retry.'));
      const raster=pdf.add('/Type /XObject /Subtype /Image /Width '+canvas.width+' /Height '+canvas.height+
        ' /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode',new Uint8Array(await image.arrayBuffer()));
      const commands=pdf.add('',content);
      ids.push(pdf.add('<< /Type /Page /Parent '+tree+' 0 R /MediaBox [0 0 '+W+' '+H+'] /Resources << /Font << '+
          fonts.resources+' >> /XObject << /PageImage '+raster+' 0 R >> >> /Contents '+commands+' 0 R /Annots ['+
          annotations.join(' ')+'] >>')+' 0 R');
    }
    canvas.width=canvas.height=1;
    pdf.object(tree,'<< /Type /Pages /Count '+ids.length+' /Kids ['+ids.join(' ')+'] >>');
    pdf.object(root,'<< /Type /Catalog /Pages '+tree+' 0 R >>');
    return pdf.finish(root,info);
  }
  window.ScreenPDF=Object.freeze({create});
})();
