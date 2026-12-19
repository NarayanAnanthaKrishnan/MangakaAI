"use client";

import { useEffect, useId, useRef, useState } from "react";
import type { CSSProperties, ReactElement } from "react";
import { createPortal } from "react-dom";

export function GemEstimateTooltip({estimate,context,children}:{estimate:string;context?:string;children:ReactElement}) {
  const id=useId();
  const anchor=useRef<HTMLSpanElement>(null);
  const timer=useRef<ReturnType<typeof setTimeout>|null>(null);
  const [open,setOpen]=useState(false);
  const [mounted,setMounted]=useState(false);
  const [position,setPosition]=useState({left:0,top:0,arrow:88,below:false});
  const show=()=>{if(timer.current)clearTimeout(timer.current);timer.current=setTimeout(()=>{setMounted(true);setOpen(true);},110);};
  const hide=()=>{if(timer.current)clearTimeout(timer.current);setOpen(false);timer.current=setTimeout(()=>setMounted(false),120);};
  useEffect(()=>{
    if(!mounted)return;
    const place=()=>{
      const box=anchor.current?.getBoundingClientRect();if(!box)return;
      const width=190, height=context?62:45;
      const left=Math.max(8,Math.min(window.innerWidth-width-8,box.left+box.width/2-width/2));
      const below=box.top<height+16;
      setPosition({left,top:below?box.bottom+9:box.top-height-9,arrow:Math.max(12,Math.min(width-12,box.left+box.width/2-left)),below});
    };
    place();window.addEventListener("resize",place);window.addEventListener("scroll",place,true);
    return()=>{window.removeEventListener("resize",place);window.removeEventListener("scroll",place,true);};
  },[mounted,context]);
  useEffect(()=>()=>{if(timer.current)clearTimeout(timer.current);},[]);
  return <span ref={anchor} className="gem-estimate-anchor" onMouseEnter={show} onMouseLeave={hide} onFocusCapture={show} onBlurCapture={hide}>
    {children}
    <span className="gem-touch-caption" aria-hidden="true">{estimate}</span>
    {mounted&&typeof document!=="undefined"&&createPortal(<span id={id} role="tooltip" className={"gem-estimate-tooltip"+(position.below?" below":"")+(!open?" closing":"")} style={{left:position.left,top:position.top,"--gem-arrow-x":`${position.arrow}px`} as CSSProperties}>
      <span className="gem-tooltip-main"><span className="gem-icon" aria-hidden="true">◆</span><strong>{estimate}</strong></span>
      {context&&<span className="gem-tooltip-context">{context}</span>}
    </span>,document.body)}
  </span>;
}
