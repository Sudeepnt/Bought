function headline(s,x,y,w,h,t){ctx.save();ctx.globalAlpha=ease((t-s.start-.3)/.6);rect(x,y,w,h,'#f4f1e8',10);rect(x,y,w,38,'#0b1823',10);rect(x,y+25,w,13,'#0b1823');text(s.publisher.toUpperCase(),x+16,y+12,tall?13:12,'#f8f6ef',600,'Mono');text(s.date,x+w-108,y+13,11,'#c7d4d7',400,'Mono');
 let size=tall?25:23,available=h-69;while(wrap(s.headline,w-36,size,'Editorial',500).length*size*1.18>available&&size>15)size--;let lines=wrap(s.headline,w-36,size,'Editorial',500),cursor=0;
 for(let row=0;row<lines.length;row++){let l=lines[row],begin=s.headline.indexOf(l,cursor),last=begin+l.length,yy=y+52+row*size*1.18;cursor=last;font(size,500,'Editorial');const offset=n=>{n=clamp(n,0,l.length);let a=Math.floor(n);return ctx.measureText(l.slice(0,a)).width+(n-a)*ctx.measureText(l.slice(a,a+1)).width};
  for(const cue of s.headline_cues||[]){if(t<cue.start)continue;let done=clamp((t-cue.start)/Math.max(.12,cue.end-cue.start)),reveal=cue.first+(cue.last-cue.first)*ease(done),a=Math.max(begin,cue.first),b=Math.min(last,reveal);if(b<=a)continue;let xx=x+18+offset(a-begin),ww=offset(b-begin)-offset(a-begin);ctx.fillStyle=done<1?'#f29cafcc':'#f5b0bdab';ctx.fillRect(xx-1,yy+3,ww+2,size*1.04)}
  text(l,x+18,yy,size,'#17242a',500,'Editorial');
 }
 text('SOURCE HEADLINE · BOUGHT CARD',x+18,y+h-22,10,'#65716f',500,'Mono');ctx.restore()}
