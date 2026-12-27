"use client";
import {useEffect} from "react";

/** Shared keyboard and scroll behavior for the studio's modal surfaces. */
export function DialogAccessibility(){
  useEffect(()=>{
    let current:HTMLElement|null=null;
    let previous:HTMLElement|null=null;
    let lastOutside=document.activeElement as HTMLElement|null;
    const overflow=document.body.style.overflow;
    // React autoFocus can run before the observer sees the new dialog.
    const rememberFocus=(event:FocusEvent)=>{
      if(!(event.target instanceof HTMLElement)||event.target.closest('[role="dialog"][aria-modal="true"]'))return;
      // Key events inside cross-origin frames do not bubble to this document.
      // Catch native focus leaving the frame at the start of the modal sequence.
      if(current?.isConnected){(controls().at(-1)||current).focus();return;}
      lastOutside=event.target;
    };
    const controls=()=>current?Array.from(current.querySelectorAll<HTMLElement>('button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),iframe:not([tabindex="-1"]),[tabindex="0"]')).filter(node=>node.getClientRects().length>0):[];
    const update=()=>{
      const dialogs=document.querySelectorAll<HTMLElement>('[role="dialog"][aria-modal="true"]');
      const next=dialogs.item(dialogs.length-1);
      if(next===current)return;
      if(!current&&next)previous=next.contains(document.activeElement)?lastOutside:document.activeElement as HTMLElement;
      current=next;
      document.body.style.overflow=current?"hidden":overflow;
      if(current){if(!current.contains(document.activeElement)){const target=controls()[0]||current;current.tabIndex=-1;target.focus();}}
      else previous?.focus();
    };
    const key=(e:KeyboardEvent)=>{
      if(!current)return;
      if(e.key==="Escape"){
        // Busy dialogs own Escape (for example, pausing an import between pages).
        const close=current.querySelector<HTMLButtonElement>('button[aria-label^="Close"]:not(:disabled)')||Array.from(current.querySelectorAll<HTMLButtonElement>('button:not(:disabled)')).find(b=>b.textContent?.trim()==="Close");
        if(close){e.preventDefault();e.stopPropagation();close.click();}return;
      }
      if(e.key!=="Tab")return;
      const nodes=controls(),index=nodes.indexOf(document.activeElement as HTMLElement);
      if(!nodes.length){e.preventDefault();current.focus();}
      else if(e.shiftKey&&index<=0){e.preventDefault();nodes.at(-1)?.focus();}
      else if(!e.shiftKey&&(index<0||index===nodes.length-1)){e.preventDefault();nodes[0].focus();}
    };
    const observer=new MutationObserver(update);observer.observe(document.body,{childList:true,subtree:true});document.addEventListener("keydown",key,true);document.addEventListener("focusin",rememberFocus,true);update();
    return()=>{observer.disconnect();document.removeEventListener("keydown",key,true);document.removeEventListener("focusin",rememberFocus,true);document.body.style.overflow=overflow;};
  },[]);
  return null;
}
