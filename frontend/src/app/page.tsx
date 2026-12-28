"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { ChangeEvent, FormEvent, ReactNode } from "react";
import { ApiError, active, api, characterAvailable, submissionRejected, pendingSubmissionRejected, label, post, read, remove, save, uploadImage, uploadValidationError } from "../lib/studio";
import type { Action, Asset, Catalog, Character, Job, Kind, Mode, Model, ModelParams, Pending, Project } from "../lib/studio";

import {spendingEstimate,spendingSummary,confirmSpend} from "../lib/spending";
import {credentialVersion,BYOK,mageKey,needKey,refreshTrial,trialEligible,trialToken,trialState,trialLoadState} from "../lib/mageKey";
import {DialogAccessibility} from "../components/DialogAccessibility";
import {TrialStatus} from "../components/TrialStatus";
import {TrialVerification} from "../components/TrialVerification";
import {MageKeyManager} from "../components/MageKeyManager";
import {Showcase} from "../components/Showcase";
import { ImportPdfModal } from "../components/ImportPdfModal";
import { resolveMangaPages } from "../lib/pdfExport";

import { ExportPdfModal } from "../components/ExportPdfModal";

import { CastStrip, CharacterDrawer } from "../components/Cast";
import type { CastEditor } from "../components/Cast";
import { ThemeControl } from "../components/ThemeControl";
import { GemEstimateTooltip } from "../components/GemEstimateTooltip";
import { UploadLimitTooltip } from "../components/UploadLimitTooltip";
import { HowItWorksSection } from "../components/studio/how-it-works-section";
import { GenreShowcaseSection } from "../components/studio/genre-showcase-section";
import type { GenreShowcaseItem } from "../components/studio/genre-showcase-section";
import { WhyUseSection } from "../components/studio/why-use-section";
import { MangaAtmosphere, MangaSheet, MangaLoadingArt, AnimeLoadingArt } from "../components/StudioEffects";

const styles = [["shonen","Shonen action"],["cozy","Cozy slice of life"],["seinen","Dark seinen"],["classic","Classic B&W"]];
const examples = ["A cat watching rain from a cozy window at night","A young swordswoman discovers a hidden forest shrine","Two friends share ramen beneath city lanterns"];
const DRAFT = "mangaka-draft";
const SHOW_GEM_BALANCE = process.env.NEXT_PUBLIC_SHOW_GEM_BALANCE === "true";
type Draft = {prompt:string;style:string;reference:Asset|null;pendingAsset?:string;mode?:Mode;choices?:Record<Kind,Selection>;formats?:Partial<Record<Kind,string>>};
type Selection = {model:string;params:ModelParams};
const actionLabels = {create:"Create manga", refine:"Change this page", regenerate:"Same story, new drawing", edit_prompt:"Rewrite the story", reanimate:"Change the video"};
const emptyDraft:Draft = {prompt:"",style:"",reference:null};
const emptySelection:Selection = {model:"",params:{}};
const modelDefaults=(model:Model):ModelParams=>({
  ...model.defaults,...(model.supports_audio_toggle?{generate_audio:model.audio_default??false}:{}),...(model.supports_draft?{draft:false}:{})
});
const savedParams=(params:ModelParams):ModelParams=>{
  const {audio,generate_audio,...rest}=params;
  const value=generate_audio??audio;
  return {...rest,...(typeof value==="boolean"?{generate_audio:value}:{})};
};
const keyFor=(m:Model)=>m.architecture+"/"+m.model_id;
const errorText=(e:unknown)=>e instanceof Error?e.message:"Something went wrong. Try again.";

function Stage({job,onStop,sourceUrl}:{job:Job;onStop:()=>void;sourceUrl?:string}){
  const [seconds,setSeconds]=useState(0);
  useEffect(()=>{const tick=()=>setSeconds(Math.max(0,Math.floor((Date.now()-Date.parse(job.created_at))/1000)));tick();const id=setInterval(tick,1000);return()=>clearInterval(id);},[job.created_at]);
  const message=job.recovery_message|| (job.submission_pending?"Saving your creation…":job.status==="queued"?"Getting your creation ready…":job.type==="manga"?"Drawing your manga…":seconds<30?"Reading your panels…":seconds<180?"Animating motion and scenes…":seconds<600?"Bringing the final cut together…":"Taking a little longer than usual…");
  return <div className={"waiting waiting-"+job.type}>
    <div key={message} className="stage-art">{job.type==="manga"?<MangaLoadingArt/>:<AnimeLoadingArt sourceUrl={sourceUrl}/>}</div>
    <h3 role="status" aria-live="polite" aria-atomic="true">{message}</h3>
    <span className="timer">{Math.floor(seconds/60)}:{String(seconds%60).padStart(2,"0")} elapsed</span>
    <p>{job.type==="anime"?"This may take a few minutes. These are approximate stages. You can start another story or refresh anytime.":"Your progress is saved."}</p>
    {!job.submission_pending&&<button className="text-button" onClick={onStop}>Stop creation</button>}
  </div>;
}

function Preview({job,kind,versions,onSelect,onAction,onChangeVideo,onAnimate,onStop,onDownload,onZoom,mode,busy,onSaveCharacter,sourceUrl,videoFormat,gemEstimate,iterationCost,hasAnime=false}:{job:Job|null;kind:Kind;versions:Job[];onSelect:(j:Job)=>void;onAction:(j:Job,a:Action)=>void;onChangeVideo?:(j:Job)=>void;onAnimate:()=>void;onStop:(j:Job)=>void;onDownload:(j:Job)=>void;onZoom:(url:string)=>void;mode:Mode;busy:boolean;onSaveCharacter?:(job:Job)=>void;sourceUrl?:string;iterationCost:(job:Job,action:Action)=>string;gemEstimate?:string;videoFormat?:ReactNode;hasAnime?:boolean}){
  const index=job?versions.findIndex(x=>x.id===job.id):-1;
  const mangaDownload=job?.output_url?.toLowerCase().split("?")[0].endsWith(".png")?"Download PNG":job?.output_url?.toLowerCase().split("?")[0].match(/\.jpe?g$/)?"Download JPEG":"Download image";
  return <section className={"preview-card preview-"+kind}>
    <div className="preview-heading"><h2>{kind==="manga"?"Your manga":"Your anime"}</h2>{job&&<span className="version-tag">Version {index+1}</span>}</div>
    <div className={"media-frame "+kind}>
      {!job?<div className="empty-media"><span>{kind==="manga"?"▤":"▷"}</span><p>{kind==="manga"?"Your manga will appear here":"Bring your manga to life"}</p></div>:active(job)?<Stage job={job} onStop={()=>onStop(job)} sourceUrl={sourceUrl}/>:job.expired?<div className="empty-media"><p>This creation has expired.</p><small>Upload or create a new version.</small></div>:job.status!=="completed"||!job.output_url?<div className="empty-media"><p>{job.status==="cancelled"?"Creation stopped":job.error_message||"This creation could not finish."}</p></div>:kind==="manga"?<button className="image-zoom" onClick={()=>onZoom(job.output_url!)} aria-label="Enlarge manga"><MangaSheet key={job.id} url={job.output_url}/></button>:<video src={job.output_url} controls playsInline preload="metadata" aria-label="Anime preview"/>}
    </div>
    {job&&<><div className="version-nav"><button disabled={index<1} onClick={()=>onSelect(versions[index-1])} aria-label={"Previous "+kind+" version"}>‹</button><span>{index+1} / {versions.length}</span><button disabled={index<0||index===versions.length-1} onClick={()=>onSelect(versions[index+1])} aria-label={"Next "+kind+" version"}>›</button>{kind==="anime"&&job.model_params_json.generate_audio===true&&<span className="audio-badge">Audio on</span>}{job.status==="completed"&&job.model_id&&<details className="model-info"><summary title="Creation details">ⓘ</summary><span>{job.selection_mode==="auto"?"Created automatically with ":"Created with "}{label(job.model_id)}{" - Charged "+job.gems_charged+" Gems"}{job.funding_source==="trial"&&" (sponsored)"}{Boolean(job.gems_refunded)&&" - Refunded "+job.gems_refunded+" Gems"}{Boolean(job.characters_used?.length)&&<small className="cast-history">Cast: {job.characters_used?.map(c=>c.name).join(", ")}</small>}</span></details>}</div>
    {job.status==="completed"&&!job.expired&&<div className="preview-actions">{kind==="manga"&&(["refine","regenerate"] as const).filter(a=>a==="refine"||job.origin!=="uploaded").map(a=>{
      const cost=iterationCost(job,a);
      return <button className="small-btn" key={a} disabled={busy} aria-description={cost} onClick={()=>onAction(job,a)}>{actionLabels[a]} - {cost}</button>;
    })}{kind==="anime"&&onChangeVideo&&<button className="small-btn" disabled={busy} onClick={()=>onChangeVideo(job)}>Change the video</button>}{kind==="manga"&&onSaveCharacter&&<button className="small-btn" onClick={()=>onSaveCharacter(job)}>Save to Cast</button>}<button className="small-btn" onClick={()=>onDownload(job)}>↓ {kind==="manga"?mangaDownload:"Download MP4"}</button></div>}
    {kind==="manga"&&job.status==="completed"&&!job.expired&&<>{videoFormat}<GemEstimateTooltip estimate={gemEstimate||"Price varies"} context="Anime from this page"><button className={hasAnime?"primary full reanimate-button":"primary full"} aria-description={gemEstimate} disabled={busy} onClick={onAnimate}>Bring to life - {gemEstimate||"Estimate unavailable"} <span>→</span></button></GemEstimateTooltip></>}</>}
  </section>;
}

export default function Studio(){
  const [importPdf,setImportPdf]=useState<File|null>(null);
  const [exportPdf,setExportPdf]=useState(false);
  const [cast,setCast]=useState<{projectId:string;characters:Character[];activeIds:string[]}|null>(null);
  const [castEditor,setCastEditor]=useState<CastEditor|null>(null);
  const [castLoading,setCastLoading]=useState(false),[castError,setCastError]=useState("");
  const [ready,setReady]=useState(false),[projects,setProjects]=useState<Project[]>([]),[project,setProject]=useState<Project|null>(null);
  const [storiesLoaded,setStoriesLoaded]=useState(false);
  const [storiesLoading,setStoriesLoading]=useState(false),[storiesError,setStoriesError]=useState(""),[openingStory,setOpeningStory]=useState<string|null>(null);
  const storiesRequest=useRef(0);
  const refreshStories=useCallback(async()=>{
    const request=++storiesRequest.current;setStoriesLoading(true);setStoriesError("");
    try{const data=await api<{projects:Project[]}>("/projects");if(request===storiesRequest.current){setProjects(data.projects);setStoriesLoaded(true);}}
    catch(e){if(request===storiesRequest.current)setStoriesError("Could not load your stories. "+errorText(e));}
    finally{if(request===storiesRequest.current)setStoriesLoading(false);}
  },[]);
  const [jobs,setJobs]=useState<Job[]>([]),[draft,setDraft]=useState<Draft>(emptyDraft),[catalog,setCatalog]=useState<Catalog|null>(null);
  const [mode,setMode]=useState<Mode>("auto"),[advanced,setAdvanced]=useState(false),[history,setHistory]=useState(false),[zoom,setZoom]=useState<string|null>(null);
  const [videoEdit,setVideoEdit]=useState<{job:Job;prompt:string;audio:boolean;mode:Mode;model:string;params:ModelParams}|null>(null);
  const [mangaId,setMangaId]=useState<string|null>(null),[animeId,setAnimeId]=useState<string|null>(null);
  const [action,setAction]=useState<Action>("create"),[target,setTarget]=useState<Job|null>(null),[kind,setKind]=useState<Kind>("manga");
  const [choices,setChoices]=useState<Record<Kind,Selection>>({manga:emptySelection,anime:emptySelection});
  const [busy,setBusy]=useState(false),[uploading,setUploading]=useState(false),[error,setError]=useState(""),[notice,setNotice]=useState(""),[uploadError,setUploadError]=useState("");
  const [search,setSearch]=useState("");
  const [remainingGems,setRemainingGems]=useState<number|null>(null);
  const [catalogLoading,setCatalogLoading]=useState(true),[catalogError,setCatalogError]=useState("");
  const referenceInput=useRef<HTMLInputElement>(null),mangaInput=useRef<HTMLInputElement>(null),composer=useRef<HTMLTextAreaElement>(null);
  const busyRef=useRef(false),projectRef=useRef<string|null>(null),jobsRef=useRef<Job[]>([]),pollRef=useRef<Record<string,number>>({}),polling=useRef(false);
  const creatingProject=useRef<Promise<string>|null>(null),castLoadVersion=useRef(0);
  const draftKey=project?"mangaka-draft-"+project.id:DRAFT;
  const allMangaVersions=jobs.filter(j=>j.project_id===project?.id&&j.type==="manga");
  const pageSlots=resolveMangaPages(project?.id||"",allMangaVersions);
  const manga=allMangaVersions.find(j=>j.id===mangaId)||allMangaVersions.at(-1)||null;
  const selectedSlot=pageSlots.find(s=>s.versions.some(v=>v.id===manga?.id));
  const mangaVersions=selectedSlot?.versions||allMangaVersions;
  const animeVersions=jobs.filter(j=>j.project_id===project?.id&&j.type==="anime"&&j.source_manga_id===manga?.id);
  const anime=animeVersions.find(j=>j.id===animeId)||animeVersions.at(-1)||null;
  const scoped=jobs.filter(j=>j.project_id===project?.id);
  const workspace=Boolean(project&&scoped.length);
  const working=scoped.some(active);
  const slotIds=new Set((selectedSlot?.versions||[manga]).filter(Boolean).map(j=>j!.id));
  const pageWorking=scoped.some(j=>active(j)&&(slotIds.has(j.id)||!!j.parent_id&&slotIds.has(j.parent_id)||!!j.source_manga_id&&slotIds.has(j.source_manga_id)));
  const locked=busy||uploading||pageWorking;
  const merge=useCallback((incoming:Job[])=>setJobs(old=>{const map=new Map(old.map(j=>[j.id,j]));for(const j of incoming)map.set(j.id,j);return [...map.values()].sort((a,b)=>a.created_at.localeCompare(b.created_at)||a.id.localeCompare(b.id));}),[]);
  useEffect(()=>{jobsRef.current=jobs;},[jobs]);
  const chooseJob=(job:Job)=>{if(job.type==="manga"){setMangaId(job.id);setAnimeId(null);}else{setMangaId(job.source_manga_id);setAnimeId(job.id);}if(projectRef.current)save("mangaka-selection-"+projectRef.current,{manga:job.type==="manga"?job.id:job.source_manga_id,anime:job.type==="anime"?job.id:null});};
  const restoreDraft=async(id:string|null)=>{
    const stored=read<Draft>(id?"mangaka-draft-"+id:DRAFT,emptyDraft);setDraft(stored);setMode(stored.mode||"auto");setChoices(stored.choices||{manga:emptySelection,anime:emptySelection});
    const assetId=stored.pendingAsset||stored.reference?.asset_id;
    if(assetId){try{const asset=await api<Asset>("/assets/"+assetId);if(projectRef.current!==id)return;setDraft(old=>({...old,reference:asset,pendingAsset:undefined}));}catch{if(projectRef.current!==id)return;setDraft(old=>({...old,reference:null,pendingAsset:undefined}));setNotice("Please attach your reference again. Your story is saved.");}}
  };
  useEffect(()=>{const update=()=>{setCatalog(old=>old?{...old}:old);if(BYOK&&mageKey())void api<Catalog>("/models").then(setCatalog).catch(()=>{});};window.addEventListener("mage-key-changed",update);return()=>window.removeEventListener("mage-key-changed",update);},[]);
  useEffect(()=>{if(!history)return;void refreshStories();const focus=()=>{if(!document.hidden)void refreshStories();};document.addEventListener("visibilitychange",focus);window.addEventListener("focus",focus);return()=>{document.removeEventListener("visibilitychange",focus);window.removeEventListener("focus",focus);storiesRequest.current++;};},[history,refreshStories]);
  const navigation=useRef(0);
  const noticeStory=useRef<string|null>(null);
  const openProject=async(id:string)=>{
    setExportPdf(false);
    const visit=++navigation.current;noticeStory.current=id;setNotice("");setVideoEdit(null);document.title="Mangaka AI";
    const data=await api<{project:Project;generations:Job[]}>("/projects/"+id);
    if(visit!==navigation.current)return;
    if(projectRef.current!==id){resetCast();setCastLoading(true);}projectRef.current=id;setProject(data.project);merge(data.generations);setTarget(null);setAction("create");setKind("manga");setMode("auto");setChoices({manga:emptySelection,anime:emptySelection});
    const selected=read<{manga:string|null;anime:string|null}>("mangaka-selection-"+id,{manga:null,anime:null});setMangaId(selected.manga);setAnimeId(selected.anime);
    await restoreDraft(id);if(visit!==navigation.current)return;window.history.replaceState(null,"","?story="+encodeURIComponent(id));setHistory(false);
  };
  useEffect(()=>{
    let alive=true;
    async function boot(){
      try{
        await api("/health");
        await refreshTrial(); // Establish the anonymous session before parallel calls.
        if(!alive)return;
        const modelsPromise=api<Catalog>("/models").then(value=>{if(alive){setCatalog(value);setCatalogError("");}}).catch(e=>{if(alive)setCatalogError(errorText(e));}).finally(()=>{if(alive)setCatalogLoading(false);});
        const [list,activeJobs]=await Promise.allSettled([api<{projects:Project[]}>("/projects"),api<{generations:Job[]}>("/generations/active")]);
        if(!alive)return;
        if(list.status==="fulfilled"){setProjects(list.value.projects);setStoriesLoaded(true);}else setStoriesError("Could not load your stories. "+errorText(list.reason));
        if(activeJobs.status==="fulfilled")merge(activeJobs.value.generations);
        const id=new URLSearchParams(window.location.search).get("story");
        if(id&&list.status==="fulfilled"&&list.value.projects.some(p=>p.id===id))await openProject(id);else await restoreDraft(null);
        void modelsPromise;
        const pending=read<Pending|null>("mangaka-pending",null);
        if(pending&&(!BYOK||mageKey())){try{const j=await post<Job>(pending.path,pending.payload);remove("mangaka-pending");merge([j]);if(projectRef.current===j.project_id)chooseJob(j);void refreshProjectTitle(j.project_id);}catch(e){if(pendingSubmissionRejected(e,pending)){remove("mangaka-pending");setError(errorText(e));}else if(pending.path==="/generations/upload-manga"){setError("Your image is uploaded. Use Recover submission to finish saving it.");}else setNotice("A submission could not be confirmed. Reopen the story to check its progress.");}}
      }catch(e){setError(errorText(e));setCatalogLoading(false);setCatalogError("Could not connect to the backend.");}finally{if(alive)setReady(true);}
    }
    void boot();return()=>{alive=false;};
    // Bootstrap establishes the anonymous session before parallel requests.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[merge]);
  useEffect(()=>{if(ready)save(draftKey,{...draft,mode,choices});},[draft,draftKey,ready,mode,choices]);
  const [,setTrialRevision]=useState(0);
  useEffect(()=>{const update=()=>setTrialRevision(value=>value+1);window.addEventListener("trial-updated",update);return()=>window.removeEventListener("trial-updated",update);},[]);
  const blockedTracking=useRef<Record<string,number>>({});
  const [trackingError,setTrackingError]=useState("");
  useEffect(()=>{
    const changed=()=>{blockedTracking.current={};setTrackingError("");pollRef.current={};};
    window.addEventListener("mage-key-changed",changed);
    return()=>window.removeEventListener("mage-key-changed",changed);
  },[]);
  useEffect(()=>{
    if(!ready)return;
    const check=async()=>{
      if(BYOK&&!mageKey()&&jobsRef.current.some(j=>active(j)&&!["trial","server"].includes(j.funding_source||"")))setNotice("Re-enter your Mage key to resume tracking this job.");
      if(polling.current)return;polling.current=true;
      try{const pending=jobsRef.current.filter(j=>(active(j)||j.billing_pending)&&(!BYOK||!!mageKey()||["trial","server"].includes(j.funding_source||""))&&blockedTracking.current[j.id]!==credentialVersion());await Promise.all(pending.map(async j=>{
        const elapsed=Date.now()-Date.parse(j.created_at),interval=j.type==="manga"?2000:Math.min(15000,5000+Math.floor(elapsed/30000)*2500);
        if(Date.now()-(pollRef.current[j.id]||0)<interval)return;pollRef.current[j.id]=Date.now();
        const version=credentialVersion();try{const next=await api<Job>("/generations/"+j.id);merge([next]);if(!active(next))window.dispatchEvent(new Event("mage-balance-refresh"));if(next.status==="completed"&&noticeStory.current===next.project_id){setNotice(next.type==="anime"?"Your anime is ready!":"Your manga is ready!");if(document.hidden)document.title="(Done!) Mangaka AI";}}catch(e){if(e instanceof ApiError&&e.code==="mage_key_mismatch"&&version===credentialVersion()){blockedTracking.current[j.id]=version;setTrackingError("This creation needs the Mage key originally used. Your story is saved.");}}
      }));}finally{polling.current=false;}
    };
    const visible=()=>{if(!document.hidden){document.title="Mangaka AI";pollRef.current={};void check();}};
    const timer=setInterval(()=>void check(),1000);document.addEventListener("visibilitychange",visible);void check();
    return()=>{clearInterval(timer);document.removeEventListener("visibilitychange",visible);};
  },[ready,merge]);
  const resetCast=()=>{castLoadVersion.current++;setCastEditor(null);setCast(null);setCastError("");setCastLoading(false);};
  const newStory=()=>{setExportPdf(false);if(busyRef.current||uploading||creatingProject.current)return;navigation.current++;noticeStory.current=null;setNotice("");setVideoEdit(null);document.title="Mangaka AI";resetCast();projectRef.current=null;setProject(null);setMangaId(null);setAnimeId(null);setTarget(null);setKind("manga");setAction("create");setMode("auto");setChoices({manga:emptySelection,anime:emptySelection});const stored=read<Draft>(DRAFT,emptyDraft);setDraft(stored);setMode(stored.mode||"auto");setChoices(stored.choices||{manga:emptySelection,anime:emptySelection});setHistory(false);window.history.replaceState(null,"","/");setError("");};
  const ensureProject=async(direct=false)=>{
    if(projectRef.current)return projectRef.current;
    if(!creatingProject.current){
      creatingProject.current=(async()=>{
        const p=await post<Project>("/projects",{title:draft.prompt.trim().slice(0,80)||(direct?"Uploaded manga":"Untitled story")});
        noticeStory.current=p.id;projectRef.current=p.id;setProject(p);setProjects(old=>[p,...old]);
        save("mangaka-draft-"+p.id,{...draft,mode,choices});remove(DRAFT);
        window.history.replaceState(null,"","?story="+p.id);
        return p.id;
      })();
    }
    try{return await creatingProject.current;}finally{creatingProject.current=null;}
  };
  const refreshProjectTitle=async(id:string)=>{
    try{
      const {project:updated}=await api<{project:Project}>("/projects/"+id);
      setProjects(old=>old.map(p=>p.id===id?{...p,...updated}:p));
      if(projectRef.current===id)setProject(updated);
    }catch{/* The title is restored on reload. */}
  };
  const currentCast=cast?.projectId===project?.id?cast:null;
  const activeCast=currentCast?.activeIds||[];
  const loadCast=useCallback(async(id:string)=>{
    const version=++castLoadVersion.current;
    const current=()=>projectRef.current===id&&castLoadVersion.current===version;
    setCastLoading(true);setCastError("");
    try{const result=await api<{characters:Character[]}>("/projects/"+id+"/characters");if(!current())return;const remembered=read<string[]>("mangaka-cast-"+id,result.characters.filter(characterAvailable).map(c=>c.id));setCast({projectId:id,characters:result.characters,activeIds:remembered.filter(cid=>result.characters.some(c=>c.id===cid))});}
    catch(e){if(current())setCastError(errorText(e));}finally{if(current())setCastLoading(false);}
  },[]);
  useEffect(()=>{if(project?.id)void loadCast(project.id);},[project?.id,loadCast]);
  const updateCast=(next:Character[],ids:string[])=>{if(!project)return;setCast({projectId:project.id,characters:next,activeIds:ids});save("mangaka-cast-"+project.id,ids);};
  const toggleCast=(id:string)=>{if(!currentCast)return;updateCast(currentCast.characters,activeCast.includes(id)?activeCast.filter(x=>x!==id):[...activeCast,id]);};
  const saveCharacter=(character:Character)=>{
    const id=character.project_id;
    if(id!==projectRef.current)return;
    const remembered=read<string[]>("mangaka-cast-"+id,activeCast);
    const ids=castEditor?.character?remembered:[...new Set([...remembered,character.id])];
    save("mangaka-cast-"+id,ids);
    setCast(old=>{
      const existing=old?.projectId===id?old.characters:[];
      const characters=existing.some(c=>c.id===character.id)?existing.map(c=>c.id===character.id?character:c):[...existing,character];
      return {projectId:id,characters,activeIds:ids};
    });
    setCastEditor(null);
    void loadCast(id);
    setNotice(character.storage_status==="temporary"?"Character saved temporarily. You can replace its image before it expires.":"Character saved.");
  };
  const removeCharacter=async(c:Character)=>{if(!window.confirm("Remove "+c.name+" from this story's cast? Previous versions will remain saved."))return;try{const response=await fetch("/api/characters/"+c.id,{method:"DELETE",credentials:"same-origin"});if(!response.ok)throw new Error("Could not remove character.");if(projectRef.current===c.project_id&&currentCast)updateCast(currentCast.characters.filter(x=>x.id!==c.id),activeCast.filter(x=>x!==c.id));}catch(e){setError(errorText(e));}};
  const compatible=(m:Model,k:Kind)=>k==="manga"?m.type==="image"&&(!(draft.reference||action==="refine"||action==="edit_prompt"&&target?.action==="refine")||m.supports_image_edit):m.type==="video"&&(m.supports_image_to_video||((action==="refine"||action==="edit_prompt"&&target?.action==="refine")&&m.supports_video_edit));
  const autoModelFor=(k:Kind)=>catalog?.models.find(m=>m.architecture===catalog.auto[k].architecture&&m.model_id===catalog.auto[k].model_id);
  const formatOptions=(k:Kind)=>{
    const presets=k==="manga"?[["2:3","Manga page"],["9:16","Mobile portrait"],["16:9","Landscape"],["1:1","Square"]]:[["16:9","Landscape"],["9:16","Reels / Shorts"],["1:1","Square"]];
    return presets.filter(([ratio])=>autoModelFor(k)?.aspect_ratios.includes(ratio));
  };
  const autoFormat=(k:Kind)=>{
    const saved=draft.formats?.[k];
    return saved&&formatOptions(k).some(([ratio])=>ratio===saved)?saved:String(catalog?.auto[k].params.aspect_ratio??(k==="manga"?"2:3":"16:9"));
  };
  const formatControl=(k:Kind)=>mode==="auto"&&formatOptions(k).length>1&&<label className="auto-format"><span className={k==="manga"?"sr-only":undefined}>{k==="manga"?"Page format":"Video format"}</span><select aria-label={k==="manga"?"Page format":"Video format"} disabled={locked} value={BYOK&&!mageKey()&&trialState()?.enabled?catalog?.auto[k].params.aspect_ratio as string:autoFormat(k)} onChange={e=>{if(BYOK&&!mageKey()&&trialState()?.enabled){window.dispatchEvent(new Event("mage-key-required"));return;}setDraft(old=>({...old,formats:{...old.formats,[k]:e.target.value}}));}}>{formatOptions(k).map(([ratio,name])=><option key={ratio} value={ratio}>{name} ({ratio})</option>)}</select></label>;
  const chosen=(k:Kind)=>catalog?.models.find(m=>keyFor(m)===choices[k].model);
  const pick=(k:Kind,m:Model)=>setChoices(old=>({...old,[k]:{model:keyFor(m),params:{...modelDefaults(m),...(m.aspect_ratios.includes(String(old[k].params.aspect_ratio||draft.formats?.[k]||""))?{aspect_ratio:String(old[k].params.aspect_ratio||draft.formats?.[k])}:{})}}}));
  const reloadCatalog=async()=>{setCatalogLoading(true);setCatalogError("");try{setCatalog(await api<Catalog>("/models"));}catch(e){setCatalogError(errorText(e));}finally{setCatalogLoading(false);}};
  useEffect(()=>{if(mode!=="custom"||!catalog)return;setChoices(old=>{const next={...old};for(const k of ["manga","anime"] as Kind[]){if(!old[k].model){const a=catalog.auto[k];const m=catalog.models.find(x=>x.architecture===a.architecture&&x.model_id===a.model_id);if(m)next[k]={model:keyFor(m),params:modelDefaults(m)};}}return next;});},[mode,catalog]);
  const switchMode=(value:Mode)=>{setMode(value);setAdvanced(value==="custom");if(value==="custom"&&!catalog&&!catalogLoading)void reloadCatalog();if(value==="custom"&&catalog){for(const k of ["manga","anime"] as Kind[]){if(!chosen(k)){const a=catalog.auto[k];const m=catalog.models.find(x=>x.architecture===a.architecture&&x.model_id===a.model_id&&compatible(x,k));if(m)pick(k,m);}}}};
  const portraitCast=action==="edit_prompt"?(target?.characters_used||[]).filter(c=>c.portrait_used!==false):
    (currentCast?.characters||[]).filter(c=>activeCast.includes(c.id)&&c.asset_id);
  const castNote=mode==="custom"&&portraitCast.length>0&&chosen(kind)&&!chosen(kind)?.supports_reference_images?
    (portraitCast.some(c=>!c.description.trim())
      ?"This model uses written descriptions. Characters with only portraits need a different model or a written description."
      :"This model will use the written character descriptions without their portraits."):"";
  const run=async(k:Kind,act:Action,parent:Job|null=null)=>{
    if(BYOK&&!mageKey()&&trialLoadState()!=="ready")return;
    if(!mageKey()&&BYOK&&(act!=="create"||mode!=="auto")){window.dispatchEvent(new Event("mage-key-required"));return;}
    if(needKey(k))return;
    if(busyRef.current||uploading||pageWorking)return;
    const instruction=draft.prompt.trim();
    if(act!=="regenerate"&&(k==="manga"||act==="refine")&&!instruction){setError("Describe your story or what you would like to change.");composer.current?.focus();return;}
    const model=chosen(k);
    if(mode==="custom"&&act!=="regenerate"&&(!model||!compatible(model,k))){setAdvanced(true);setError("Choose a model that supports this creation.");return;}
    let selectedIds=activeCast;
    if(act==="create"||act==="refine"){
      if(projectRef.current&&castLoading){setError("Your cast is loading. Try again shortly.");return;}
      if(projectRef.current&&castError){if(!window.confirm("Your cast could not be loaded. Continue without characters?"))return;selectedIds=[];}
      const selectedCharacters=(currentCast?.characters||[]).filter(c=>selectedIds.includes(c.id));
      const usePortraits=mode==="auto"||Boolean(model?.supports_reference_images);
      const selectedPortraits=selectedCharacters.filter(c=>c.asset_id);
      if(!usePortraits&&selectedPortraits.length){
        const portraitOnly=selectedPortraits.filter(c=>!c.description.trim());
        const message=portraitOnly.length
          ?"This model uses written descriptions. Characters with only portraits will be left out. Continue?"
          :"This model will use your character descriptions without their portraits. Continue?";
        if(!window.confirm(message))return;
        selectedIds=selectedIds.filter(id=>!portraitOnly.some(c=>c.id===id));
      }
      if(selectedCharacters.some(c=>selectedIds.includes(c.id)&&(usePortraits?!characterAvailable(c):!c.description.trim()))){setError("A selected character is unavailable. Replace or remove its portrait, add a description, or turn it off.");return;}
      const base=k==="manga"?Number(act==="refine")+Number(Boolean(draft.reference)):Number(!(act==="refine"&&mode==="custom"&&model?.supports_video_edit));
      const autoModel=catalog?.models.find(m=>m.architecture===catalog.auto[k].architecture&&m.model_id===catalog.auto[k].model_id);
      const effective=mode==="auto"?autoModel:model;
      const capacity=effective?(effective.supports_reference_images?(effective.supports_additional_references?effective.max_references:1):0):undefined;
      const portraitCount=usePortraits?selectedPortraits.length:0;
      if(portraitCount&&capacity!==undefined&&portraitCount+base>capacity){setError("You can include up to "+Math.max(0,capacity-base)+" character portraits at a time for this creation.");return;}
    }
    if(act==="edit_prompt"&&mode==="custom"&&model&&!model.supports_reference_images){
      const originalPortraits=(parent?.characters_used||[]).filter(c=>c.portrait_used!==false);
      if(originalPortraits.some(c=>!c.description.trim())){setError("An original character has only a portrait. Choose a model that supports character images.");return;}
      if(originalPortraits.length&&!window.confirm("This model will use the original character descriptions without their portraits. Continue?"))return;
    }
    busyRef.current=true;setBusy(true);setError("");setNotice("");
    try{
      if(read<Pending|null>("mangaka-pending",null))throw new Error("A previous submission is unconfirmed. Use Recover submission first.");
      const sponsored=BYOK&&trialEligible(k)&&act==="create"&&mode==="auto";
      const token=sponsored?await trialToken():"";
      const pid=await ensureProject();
      const payload:Record<string,unknown>={project_id:pid,user_prompt:act==="regenerate"?"":instruction,action:act,selection_mode:mode,idempotency_key:crypto.randomUUID()};
      if(act==="create"||act==="refine")payload.character_ids=selectedIds;
      if(parent)payload.parent_id=parent.id;
      if(k==="anime"){payload.source_manga_id=parent?.source_manga_id||manga?.id;if(act==="create")payload.user_prompt="";}
      if(k==="manga"&&draft.reference&&act!=="regenerate"&&act!=="edit_prompt")payload.reference_asset_id=draft.reference.asset_id;
      if(k==="manga"&&draft.style)payload.style=draft.style;
      if(mode==="custom"&&model&&act!=="regenerate"){payload.architecture=model.architecture;payload.model_id=model.model_id;payload.model_params=Object.fromEntries(Object.entries(choices[k].params).filter(([,v])=>v!==""));}
      if(mode==="auto"&&act!=="regenerate"&&autoModelFor(k))payload.model_params={aspect_ratio:autoFormat(k)};
      if(sponsored){payload.funding="trial";payload.trial_token=token;payload.model_params={};delete payload.architecture;delete payload.model_id;}
      if(!sponsored){
        const replay=act==="regenerate"&&parent;
        const effective=replay?catalog?.models.find(m=>m.architecture===parent.architecture&&m.model_id===parent.model_id):mode==="auto"?autoModelFor(k):model;
        const settings:ModelParams=replay?savedParams(parent.model_params_json):mode==="auto"?{...catalog?.auto[k].params,...payload.model_params as ModelParams}:{...effective?.defaults,...payload.model_params as ModelParams};
        if(!effective)throw new Error("Model settings are unavailable. Choose a model and try again.");
        if(!confirmSpend(act==="create"?(k==="anime"?"Create anime":"Create manga"):actionLabels[act],effective.name,settings,spendingEstimate(effective,settings,k==="anime",act==="refine"||(act==="regenerate"&&parent?.action==="refine"&&k==="anime")),BYOK))return;
      }
      const path="/generations/"+k;save("mangaka-pending",{path,payload});
      const j=await post<Job>(path,payload);window.dispatchEvent(new Event("mage-balance-refresh"));remove("mangaka-pending");merge([j]);chooseJob(j);void refreshProjectTitle(pid);setTarget(null);setAction("create");setDraft(old=>({...old,prompt:""}));setKind("manga");
    }catch(e){if(BYOK&&!mageKey())void refreshTrial();if(submissionRejected(e))remove("mangaka-pending");setError(errorText(e));}finally{busyRef.current=false;setBusy(false);}
  };
  const animate=()=>{
    if(busyRef.current||uploading||pageWorking||!manga)return;
    if(!BYOK||mageKey()){void run("anime","create");return;}
    setNotice("");
    const source=manga, pid=projectRef.current, visit=navigation.current;
    window.dispatchEvent(new CustomEvent("mage-key-required",{detail:{animate:()=>{
      if(projectRef.current!==pid||navigation.current!==visit)return;
      const saved=jobsRef.current.find(job=>job.id===source.id);
      if(!saved||saved.status!=="completed"||saved.expired){setError("This manga is no longer available. Select a completed page to animate.");return;}
      void run("anime","create");
    }}}));
  };
  const recover=async()=>{const p=read<Pending|null>("mangaka-pending",null);if(!p)return;setBusy(true);try{if(p.payload.funding==="trial")p.payload.trial_token=await trialToken();const j=await post<Job>(p.path,p.payload);remove("mangaka-pending");merge([j]);if(projectRef.current===j.project_id)chooseJob(j);void refreshProjectTitle(j.project_id);setError("");}catch(e){if(pendingSubmissionRejected(e,p))remove("mangaka-pending");setError(errorText(e));}finally{setBusy(false);}};
  const upload=async(file:File,direct:boolean)=>{
    if(needKey())return;
    if(uploading||busyRef.current||castEditor)return;const invalid=uploadValidationError(file);if(invalid){setError(invalid);if(direct)setUploadError(invalid);return;}
    setUploading(true);setError("");setUploadError("");
    try{
      const asset=await uploadImage(file,ticket=>{if(!direct){const next={...draft,pendingAsset:ticket.asset_id};setDraft(next);save(draftKey,{...next,mode,choices});}});
      if(direct){const pid=await ensureProject(true);const path="/generations/upload-manga",payload={project_id:pid,asset_id:asset.asset_id,idempotency_key:crypto.randomUUID()};save("mangaka-pending",{path,payload});const j=await post<Job>(path,payload);remove("mangaka-pending");merge([j]);chooseJob(j);void refreshProjectTitle(pid);setDraft(old=>({...emptyDraft,formats:old.formats}));}
      else{const next={...draft,reference:asset,pendingAsset:undefined};setDraft(next);save(draftKey,{...next,mode,choices});}
    }catch(e){setError(errorText(e));if(direct)setUploadError(errorText(e));}finally{setUploading(false);}
  };
  const importFile=(file:File)=>{if(needKey())return;if(file.type==="application/pdf"||/\.pdf$/i.test(file.name)){if(file.size>50*1024*1024){setUploadError("Choose a PDF up to 50 MB.");return;}if(scoped.filter(j=>j.origin==="uploaded"&&j.pdf_import_id).length>=10){setError("This story already has 10 PDF-imported pages.");return;}setImportPdf(file);}else void upload(file,true);};
  const fileChange=(event:ChangeEvent<HTMLInputElement>,direct:boolean)=>{const file=event.target.files?.[0];event.target.value="";if(file){if(direct)importFile(file);else void upload(file,false);}};
  const beginAction=(job:Job,act:Action)=>{chooseJob(job);if(act==="regenerate"){void run(job.type,act,job);return;}setKind(job.type);setTarget(job);setAction(act);setDraft(old=>({...old,prompt:act==="edit_prompt"?job.user_prompt:"",reference:null,formats:{...old.formats,...(typeof job.model_params_json.aspect_ratio==="string"?{[job.type]:job.model_params_json.aspect_ratio}:{})}}));if(act==="edit_prompt"&&job.reference_asset_id)void api<Asset>("/assets/"+job.reference_asset_id).then(reference=>setDraft(old=>({...old,reference}))).catch(()=>{});if(act==="edit_prompt")setMode(job.selection_mode==="auto"&&job.model_id===catalog?.auto[job.type].model_id?"auto":"custom");if(act==="edit_prompt"&&job.model_id)setChoices(old=>({...old,[job.type]:{model:job.architecture+"/"+job.model_id,params:savedParams(job.model_params_json)}}));setTimeout(()=>composer.current?.focus(),0);};
  const stop=async(j:Job)=>{if(!window.confirm("Stopping this creation may still use credits. Stop creation?"))return;try{merge([await post<Job>("/generations/"+j.id+"/cancel",{})]);}catch(e){setError(errorText(e));}};
  const download=async(j:Job)=>{const endpoint="/api/generations/"+j.id+"/download";try{const info=await api<{url:string;filename:string}>("/generations/"+j.id+"/download?direct=true");const result=await fetch(info.url,{credentials:"omit"});if(!result.ok)throw new Error();const blob=await result.blob();const url=URL.createObjectURL(blob);const link=document.createElement("a");link.href=url;link.download=info.filename+(j.type==="anime"?".mp4":blob.type==="image/png"?".png":".jpg");link.click();setTimeout(()=>URL.revokeObjectURL(url),30000);}catch{window.location.assign(endpoint);}};
  const submit=(e:FormEvent)=>{e.preventDefault();if(needKey())return;void run(kind,action,target);};
  useEffect(()=>{
    if(!advanced&&!history&&!zoom&&!videoEdit)return;
    const previous=document.activeElement as HTMLElement|null;
    const dialog=document.querySelector<HTMLElement>('[role="dialog"]');
    const focusable=()=>Array.from(dialog?.querySelectorAll<HTMLElement>('button:not([disabled]),input:not([disabled]),select:not([disabled]),a[href],textarea:not([disabled])')||[]);
    focusable()[0]?.focus();
    const keyboard=(event:KeyboardEvent)=>{
      if(event.key==="Escape"){setAdvanced(false);setHistory(false);setZoom(null);setVideoEdit(null);}
      if(event.key==="Tab"){
        const items=focusable(),first=items[0],last=items.at(-1);
        if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus();}
        else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}
      }
    };
    window.addEventListener("keydown",keyboard);
    return()=>{window.removeEventListener("keydown",keyboard);previous?.focus();};
  },[advanced,history,zoom,videoEdit]);
  const castStrip=<CastStrip characters={currentCast?.characters||[]} activeIds={activeCast} loading={castLoading} error={castError} note={castNote} editingOriginal={action==="edit_prompt"} onToggle={toggleCast} onAdd={()=>setCastEditor({})} onEdit={character=>setCastEditor({character})} onDelete={c=>void removeCharacter(c)} disabled={!ready||busy||uploading} onRetry={()=>{if(projectRef.current)void loadCast(projectRef.current);}}/>;
  const focusComposer=(focus=true)=>{
    if(focus)composer.current?.focus({preventScroll:true});
    composer.current?.scrollIntoView({behavior:window.matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth",block:"center"});
  };
  const useGenrePrompt=(item:GenreShowcaseItem)=>{
    setDraft(old=>({...old,prompt:item.prompt,style:item.stylePreset??old.style}));
    focusComposer();
  };
  const useFeature=(id:string)=>{
    if(id==="consistent-cast"){
      focusComposer(false);
      if(!uploading&&!busy&&kind!=="anime"&&action!=="edit_prompt")referenceInput.current?.click();
    }else if(id==="manga-to-anime"){
      focusComposer(false);
      if(ready&&!uploading&&!busy)mangaInput.current?.click();
    }else if(id==="plain-english"||id==="branching-edits")focusComposer();
  };
  const estimateText=(k:Kind,clipEdit=false,original?:Job,selected?:{model:Model;params:ModelParams})=>{
    const model=selected?.model??(original?catalog?.models.find(m=>m.architecture===original.architecture&&m.model_id===original.model_id)
      :mode==="auto"?autoModelFor(k):chosen(k));
    const params=selected?.params??(original?savedParams(original.model_params_json):mode==="auto"?catalog?.auto[k].params:choices[k].params);
    return spendingEstimate(model,params||{},k==="anime",clipEdit);
  };
  const iterationCost=(job:Job,a:Action)=>{
    if(a==="refine")return "Estimate unavailable";
    return estimateText(job.type,job.type==="anime"&&job.action==="refine",job);
  };

  const billingTotal=jobs.reduce((total,j)=>total+j.gems_charged-(j.gems_refunded||0),0);
  useEffect(()=>{
    if(!ready||!(SHOW_GEM_BALANCE||BYOK&&mageKey()))return;
    let current=true;
    const refresh=()=>{if(BYOK&&!mageKey()){setRemainingGems(null);return;}const version=credentialVersion();void api<{remaining_gems:number|null}>("/balance").then(value=>{
      if(current&&version===credentialVersion())setRemainingGems(value.remaining_gems);
    }).catch(()=>{if(current)setRemainingGems(null);});};
    refresh();
    const onVisible=()=>{if(!document.hidden)refresh();};
    document.addEventListener("visibilitychange",onVisible);window.addEventListener("mage-key-changed",refresh);
    return ()=>{current=false;document.removeEventListener("visibilitychange",onVisible);window.removeEventListener("mage-key-changed",refresh);};
  },[ready,billingTotal]);
  const videoEditModel=videoEdit&&catalog?.models.find(model=>keyFor(model)===videoEdit.model);
  const videoEditPrice=videoEdit&&videoEditModel
    ?estimateText("anime",false,undefined,{model:videoEditModel,params:{...videoEdit.params,generate_audio:videoEdit.audio}})
    :"Estimate unavailable";
  const openVideoEdit=(job:Job)=>{
    const params=savedParams(job.model_params_json);
    setVideoEdit({job,prompt:job.user_prompt||"",audio:Boolean(params.generate_audio),mode:job.selection_mode,
      model:job.architecture+"/"+job.model_id,params});
  };
  const submitVideoEdit=async()=>{
    if(needKey())return;
    if(!videoEdit||busyRef.current||pageWorking)return;
    const selected=structuredClone(videoEdit);
    const model=videoEditModel;
    if(selected.mode==="custom"&&(!model||!model.supports_image_to_video)){
      setError("Choose a video model that can animate your manga page.");return;
    }
    busyRef.current=true;setBusy(true);setError("");setNotice("");
    try{
      if(read<Pending|null>("mangaka-pending",null))throw new Error("A previous submission is unconfirmed. Use Recover submission first.");
      const payload:Record<string,unknown>={prompt:selected.prompt,selection_mode:selected.mode,
        idempotency_key:crypto.randomUUID()};
      if(model?.supports_audio_toggle)payload.generate_audio=selected.audio;
      if(model?.supports_draft)payload.draft=selected.params.draft===true;
      if(selected.mode==="custom"&&model){payload.architecture=model.architecture;payload.model_id=model.model_id;}
      for(const key of ["duration","resolution","aspect_ratio"]){
        if(selected.mode==="custom"&&selected.params[key])payload[key]=selected.params[key];
      }
      if(!model||keyFor(model)!==selected.model)throw new Error("The selected video model is unavailable. Select it again.");
      const settings={...model.defaults,...selected.params,generate_audio:selected.audio};
      if(!confirmSpend("Create new cut",model.name,settings,spendingEstimate(model,settings,true),BYOK))return;
      const path="/generations/"+selected.job.id+"/reanimate";
      save("mangaka-pending",{path,payload});
      const next=await post<Job>(path,payload);
      window.dispatchEvent(new Event("mage-balance-refresh"));
      remove("mangaka-pending");merge([next]);chooseJob(next);setVideoEdit(null);
    }catch(e){if(submissionRejected(e))remove("mangaka-pending");setError(errorText(e));}finally{busyRef.current=false;setBusy(false);}
  };
  const freeManga=BYOK&&trialEligible("manga")&&kind==="manga"&&action==="create"&&mode==="auto";
  const composerBlock=<form className="composer" onSubmit={submit}>
    {target&&<div className="target-bar"><span>{actionLabels[action]} {kind} · {label(target.model_id)}</span><button type="button" aria-label="Cancel editing" onClick={()=>{setTarget(null);setAction("create");setKind("manga");setDraft(old=>({...old,prompt:""}));}}>×</button></div>}
    <label className="sr-only" htmlFor="story-prompt">{action==="refine"?"What would you like to change?":action==="edit_prompt"?"Rewrite the story":"What story do you want to create?"}</label>
    <textarea ref={composer} id="story-prompt" value={draft.prompt} disabled={!ready} onChange={e=>setDraft(old=>({...old,prompt:e.target.value}))} placeholder={action==="refine"?"What would you like to change?":action==="edit_prompt"?"Rewrite the story":"A cat watching rain from a cozy window…"} maxLength={6000} rows={3}/>
    {draft.reference&&<div className="attachment"><img src={draft.reference.url} alt="Attached reference"/><span>Image reference</span><button type="button" aria-label="Remove reference" onClick={()=>setDraft(old=>({...old,reference:null,pendingAsset:undefined}))}>×</button></div>}
    {workspace&&kind==="manga"&&<div className="sidebar-format">{formatControl("manga")}</div>}
    <div className="composer-footer"><div className="composer-tools"><button type="button" className="attachment-control" aria-label="Add reference" title="Add reference" disabled={uploading||busy||kind==="anime"||action==="edit_prompt"} onClick={()=>referenceInput.current?.click()}>+</button>{!workspace&&!project&&<button type="button" className="cast-add" disabled={!ready||locked||castLoading} onClick={()=>setCastEditor({})}>+ Character</button>}<div className="composer-mode" role="group" aria-label="Creation mode"><button type="button" aria-pressed={mode==="auto"} className={mode==="auto"?"mode active-mode":"mode"} onClick={()=>switchMode("auto")}>Auto</button><button type="button" aria-pressed={mode==="custom"} className={mode==="custom"?"mode active-mode":"mode"} onClick={()=>switchMode("custom")}>Choose models</button></div>{kind==="manga"&&!workspace&&formatControl("manga")}</div><div className="composer-action"><GemEstimateTooltip estimate={freeManga?"Free manga: no Mage key needed":estimateText(kind,action==="refine")} context={mode==="auto"?(kind==="manga"?"Auto / Manga page":"Auto / Anime"):(chosen(kind)?.name||"Custom")}><button type="submit" className="primary composer-submit" aria-description={freeManga?"Free manga, no Mage key needed":estimateText(kind,action==="refine")} disabled={!ready||locked||castLoading||!draft.prompt.trim()||(BYOK&&!mageKey()&&trialLoadState()!=="ready")}>{uploading?"Uploading…":busy?"Saving…":freeManga?"Create free manga":BYOK&&!mageKey()?(trialLoadState()==="loading"?"Checking availability...":trialLoadState()==="error"?"Retry availability below":"Connect key to create"):actionLabels[action]} {!freeManga&&(!BYOK||mageKey())&&<span> - {estimateText(kind,action==="refine")}</span>} <span>→</span></button></GemEstimateTooltip></div></div>
    {mode==="auto"&&<p className="muted">{spendingSummary(autoModelFor(kind)?.name||"Auto",catalog?.auto[kind].params||{})}</p>}
    <TrialStatus/>
  </form>;
  if(!ready)return <main className="studio-loading" role="status">Loading your studio…</main>;
  return <div className="shell">
    <MangaAtmosphere welcome={!workspace} working={working}/>
    <DialogAccessibility/><header className="topbar"><button className="brand" onClick={newStory}><span className="brand-mark">漫</span><span>Mangaka<span className="brand-ai"> AI</span></span></button><nav aria-label="Studio navigation"><ThemeControl/><MageKeyManager projectId={project?.id??null} onUseFree={()=>{setMode("auto");setKind("manga");setAction("create");setTarget(null);setTimeout(()=>composer.current?.focus(),0);}}/><button className="text-button" disabled={!ready||busy||uploading} onClick={()=>setHistory(true)}>My stories {projects.length>0&&<small>{projects.length}</small>}</button><button className="outline" disabled={!ready||busy||uploading} onClick={newStory}>＋ New story</button></nav></header><TrialVerification/>
    <input className="sr-only" ref={referenceInput} type="file" accept="image/jpeg,image/png" onChange={e=>fileChange(e,false)}/><input className="sr-only" ref={mangaInput} type="file" accept="image/jpeg,image/png,application/pdf,.pdf" onChange={e=>fileChange(e,true)}/>
    {notice&&<div className="toast" role="status">{notice}<button onClick={()=>setNotice("")} aria-label="Dismiss message">×</button></div>}
    <main className={workspace?"workspace":"welcome"}>
      {trackingError&&<div className="error-banner" role="status">{trackingError}<button className="outline" onClick={()=>window.dispatchEvent(new Event("mage-key-required"))}>Reconnect original key</button></div>}
      {error&&<div className="error-banner" role="alert">{error}<button aria-label="Dismiss error" onClick={()=>setError("")}>×</button>{read<Pending|null>("mangaka-pending",null)&&<button onClick={()=>void recover()}>Recover submission</button>}</div>}
      {!workspace?<><section className="hero" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();const file=e.dataTransfer.files[0];if(file)importFile(file);}}><div className="eyebrow"><span/> MANGA TO ANIME STUDIO <span/></div><h1>Your story,<br/><em>in motion.</em></h1><p>Turn an idea into manga, then bring it to life as anime.</p>{composerBlock}{project&&<div className="welcome-cast">{castStrip}</div>}<div className="chips">{styles.map(([value,name])=><button key={value} aria-pressed={draft.style===value} className={draft.style===value?"chip selected":"chip"} onClick={()=>setDraft(old=>({...old,style:old.style===value?"":value}))}>{name}</button>)}</div><div className="upload-or"><span/>or<span/></div><UploadLimitTooltip><button className="upload-link" disabled={!ready||uploading||busy} onClick={()=>{if(!needKey())mangaInput.current?.click();}}>↑ Upload your own manga</button></UploadLimitTooltip>{uploadError&&<p className="upload-inline-error" role="alert">{uploadError}</p>}<div className="sample-prompts">{examples.map((p,i)=><button key={p} onClick={()=>setDraft(old=>({...old,prompt:p}))}>{["Rainy evening","Forest adventure","Late-night ramen"][i]} ↗</button>)}</div></section>
      <Showcase/>
      <HowItWorksSection onCtaClick={()=>composer.current?.focus()}/>
      <GenreShowcaseSection onUsePrompt={useGenrePrompt}/>
      <WhyUseSection onAction={useFeature}/>
      </>:<>
      <div className="workspace-title"><div><span className="eyebrow">YOUR STUDIO</span><h1>{project?.title}</h1></div><button className="outline" disabled={!scoped.some(j=>j.type==="manga"&&j.status==="completed"&&j.output_url)} onClick={()=>setExportPdf(true)}>Finish Manga (PDF)</button><button className="outline" disabled={uploading||busy||working} onClick={()=>{if(!needKey())mangaInput.current?.click();}}>↑ Upload manga</button></div>
      {castStrip}
      <div className="studio-grid"><aside className="conversation"><h2>Creative conversation</h2><div className="conversation-list">{scoped.length===0&&<p className="muted">Describe your story to begin.</p>}{scoped.map(j=><button key={j.id} className={"conversation-entry "+((j.id===manga?.id||j.id===anime?.id)?"entry-selected":"")} onClick={()=>chooseJob(j)}><span className="entry-kind">{j.type==="manga"?"▤ Manga":"▷ Anime"} · {actionLabels[j.action]}</span><strong>{j.user_prompt|| (j.origin==="uploaded"?"Uploaded manga":"Bring to life")}</strong><span className="entry-status">{j.status.replace("_"," ")}</span></button>)}</div>{manga?.status==="completed"&&!manga.expired&&manga.origin!=="uploaded"&&<button type="button" className="conversation-rewrite" disabled={locked} onClick={()=>beginAction(manga,"edit_prompt")}>Rewrite the story</button>}{target&&action==="refine"&&<div className="chips compact">{(kind==="anime"?["Slower camera","Smoother motion","More dramatic"]:["Add rain","More dramatic","Brighter mood"]).map(p=><button className="chip" key={p} onClick={()=>setDraft(old=>({...old,prompt:p}))}>{p}</button>)}</div>}{composerBlock}{working&&<p className="muted">Your creation is saved. Start another story anytime.</p>}</aside>
      <div className="studio-preview-area">
      {pageSlots.length>1&&<nav className="manga-page-strip" aria-label="Manga pages">{pageSlots.map((slot,i)=><button className="outline" key={slot.id} aria-pressed={slot.versions.some(v=>v.id===manga?.id)} disabled={busy||uploading} onClick={()=>chooseJob(slot.versions[slot.versions.length-1])}>Page {i+1}</button>)}</nav>}
      <div className="preview-grid"><Preview iterationCost={iterationCost} job={manga} kind="manga" versions={mangaVersions} hasAnime={Boolean(anime)} onSelect={chooseJob} onAction={beginAction} onAnimate={animate} gemEstimate={estimateText("anime")} videoFormat={<>{formatControl("anime")}<p className="muted">{spendingSummary((mode==="auto"?autoModelFor("anime"):chosen("anime"))?.name||"Anime",mode==="auto"?catalog?.auto.anime.params||{}:choices.anime.params)}</p></>} onStop={j=>void stop(j)} onDownload={j=>void download(j)} onZoom={setZoom} mode={mode} busy={locked} onSaveCharacter={source=>{if(castLoading){setNotice("Your cast is loading. Try again shortly.");return;}setCastEditor({source});}}/><Preview iterationCost={iterationCost} job={anime} kind="anime" onChangeVideo={openVideoEdit} sourceUrl={manga?.status==="completed"&&!manga.expired?manga.output_url||undefined:undefined} versions={animeVersions} onSelect={chooseJob} onAction={beginAction} onAnimate={()=>{}} onStop={j=>void stop(j)} onDownload={j=>void download(j)} onZoom={setZoom} mode={mode} busy={locked}/></div></div></div></>}
    </main>
    <footer className="footer">Mangaka AI <span>Made for storytellers.</span><span>Powered by Mage</span></footer>
    {castEditor&&<CharacterDrawer key={castEditor.character?.id||castEditor.source?.id||"new"} ensureProject={ensureProject} editor={castEditor} pages={mangaVersions.filter(j=>j.status==="completed"&&!j.expired&&j.output_url)} onClose={()=>setCastEditor(null)} onSaved={saveCharacter}/>}
    {videoEdit&&<div className="overlay" onClick={()=>setVideoEdit(null)}><section className="drawer video-edit-drawer" role="dialog" aria-modal="true" aria-label="Change the video" onClick={event=>event.stopPropagation()}>
      <div className="drawer-head"><h2>Change the video</h2><button className="close" aria-label="Close video editor" onClick={()=>setVideoEdit(null)}>&times;</button></div>
      <label className="video-edit-label" htmlFor="video-edit-prompt">What should change?</label>
      <textarea id="video-edit-prompt" value={videoEdit.prompt} maxLength={6000} placeholder="e.g., Faster camera pan, heavier rain, no dialogue" onChange={event=>setVideoEdit(old=>old&&({...old,prompt:event.target.value}))}/>
      <div className="video-edit-chips">{["More dynamic motion","Heavier rain","Slower & moody","Closer camera framing"].map(value=><button type="button" className="chip" key={value} onClick={()=>setVideoEdit(old=>old&&({...old,prompt:[old.prompt.trim(),value].filter(Boolean).join(". ")}))}>{value}</button>)}</div>
      <div className="video-edit-options"><label>Mode<select aria-label="Video edit mode" value={videoEdit.mode} onChange={event=>setVideoEdit(old=>old&&({...old,mode:event.target.value as Mode}))}><option value="auto">Auto</option><option value="custom">Choose models</option></select></label>
      {videoEdit.mode==="custom"&&<><label>Video model<select aria-label="Change video model" value={videoEdit.model} onChange={event=>{const model=catalog?.models.find(item=>keyFor(item)===event.target.value);if(model)setVideoEdit(old=>old&&({...old,mode:"custom",model:keyFor(model),params:modelDefaults(model),audio:model.audio_default??false}));}}><option value="">Select a video model</option>{catalog?.models.filter(model=>model.type==="video"&&model.supports_image_to_video).map(model=><option key={keyFor(model)} value={keyFor(model)}>{model.name}</option>)}</select></label>
      {videoEditModel&&([['duration',videoEditModel.durations],['resolution',videoEditModel.resolutions],['aspect_ratio',videoEditModel.aspect_ratios]] as [string,string[]][]).filter(([,values])=>values.length>0).map(([key,values])=><label key={key}>{key.replace('_',' ')}<select aria-label={'Change video '+key.replace('_',' ')} value={String(videoEdit.params[key]??videoEditModel.defaults[key]??values[0])} onChange={event=>setVideoEdit(old=>old&&({...old,params:{...old.params,[key]:event.target.value}}))}>{values.map(value=><option key={value} value={value}>{value}</option>)}</select></label>)}</>}
      {videoEditModel?.supports_audio_toggle&&<label className="audio-option"><input type="checkbox" checked={videoEdit.audio} aria-label="Video audio" onChange={event=>setVideoEdit(old=>old&&({...old,audio:event.target.checked}))}/><span>Audio <small>Native audio can feel more animatic; turn off for smoother motion.</small></span></label>}</div>
      <p className="muted">{spendingSummary(videoEditModel?.name||"Model unavailable",{...videoEditModel?.defaults,...videoEdit.params,generate_audio:videoEdit.audio})}</p>
      <p className="muted">Uses your same manga page&mdash;no extra manga Gems.</p>
      <GemEstimateTooltip estimate={videoEditPrice} context={videoEdit.mode==="auto"?"Auto / Anime":(videoEditModel?.name||"Custom")+" / Anime"}><button className="primary full" disabled={busy||pageWorking} aria-description={videoEditPrice} onClick={()=>void submitVideoEdit()}>Create new cut - {videoEditPrice} &rarr;</button></GemEstimateTooltip>
    </section></div>}
    {advanced&&<div className="overlay" onClick={()=>setAdvanced(false)}><section className="drawer" role="dialog" aria-modal="true" aria-label="Choose models" onClick={e=>e.stopPropagation()}><div className="drawer-head"><h2>Choose models</h2>{(SHOW_GEM_BALANCE||BYOK&&mageKey())&&<small className="balance-note">{remainingGems===null?"Shared demo balance":remainingGems.toLocaleString("en-US")+" Gems left"}</small>}<button className="close" onClick={()=>setAdvanced(false)} aria-label="Close models">×</button></div><p className="muted">Choose how your next creation is made.</p>{catalog?.models.length===0&&<p role="status">Custom models are temporarily unavailable. Connect your Mage key to load model choices.</p>}<input className="search" placeholder="Search models" aria-label="Search models" value={search} onChange={e=>setSearch(e.target.value)}/>{(["manga","anime"] as Kind[]).map(k=>{const m=chosen(k);const filtered=catalog?.models.filter(x=>compatible(x,k)&&(!search||x.name.toLowerCase().includes(search.toLowerCase())||keyFor(x)===choices[k].model))||[];return <div className="model-section" key={k}><label>{k==="manga"?"Image model":"Video model"}</label><select aria-label={k==="manga"?"Image model":"Video model"} value={choices[k].model} onChange={e=>{const next=filtered.find(x=>keyFor(x)===e.target.value);if(next)pick(k,next);}}><option value="">Choose a compatible model</option>{filtered.map(x=><option key={keyFor(x)} value={keyFor(x)}>{x.name}</option>)}</select>{m&&<><div className="model-choice-heading"><strong>{m.name}</strong>{m.is_new&&<span className="new-badge">New</span>}<span className="drawer-estimate" aria-live="polite"><span aria-hidden="true">&#9670;</span> {estimateText(k,k==="anime"&&action==="refine")}</span></div><p>{m.description}</p>{!compatible(m,k)&&<p className="error-text">Choose a compatible model for this action.</p>}{k==="anime"&&action==="refine"&&<p>{m.supports_video_edit?"Edit existing video":"Create a new take"}</p>}<div className="param-grid">{([["duration",m.durations],["resolution",m.resolutions],["aspect_ratio",m.aspect_ratios]] as [string,string[]][]).filter(([,values])=>values.length>0).map(([param,values])=><label key={param}>{param.replace("_"," ")}<select aria-label={(k==="anime"?"Video ":"Image ")+param.replace("_"," ")} disabled={values.length===1} value={values.length===1?values[0]:String(choices[k].params[param]??"")} onChange={e=>setChoices(old=>({...old,[k]:{...old[k],params:{...old[k].params,[param]:e.target.value,...(param==="resolution"&&e.target.value!=="480p"?{draft:false}:{})}}}))}>{values.length>1&&<option value="">Default</option>}{values.map(v=><option key={v}>{v}</option>)}</select></label>)}</div>{m.supports_draft&&<label className="audio-option"><input type="checkbox" aria-label="Draft mode" checked={choices[k].params.draft===true} onChange={e=>setChoices(old=>({...old,[k]:{...old[k],params:{...old[k].params,draft:e.target.checked,...(e.target.checked?{resolution:"480p"}:{})}}}))}/><span>Draft mode <small>Quick 480p take</small></span></label>}{k==="anime"&&m.supports_audio_toggle&&<label className="audio-option"><input type="checkbox" aria-label="Audio" checked={typeof choices[k].params.generate_audio==="boolean"?Boolean(choices[k].params.generate_audio):m.audio_default??false} onChange={e=>setChoices(old=>({...old,[k]:{...old[k],params:{...savedParams(old[k].params),generate_audio:e.target.checked}}}))}/><span>Audio <small>Ambient sound and effects</small></span></label>}</>}</div>;})}{!catalog&&(catalogLoading?<p role="status">Loading models...</p>:<div role="alert"><p>{catalogError||"Model choices are temporarily unavailable."}</p><button className="outline" onClick={()=>void reloadCatalog()}>Retry loading models</button></div>)}<button className="primary full" onClick={()=>setAdvanced(false)}>Done</button><button className="text-button" onClick={()=>switchMode("auto")}>Return to Auto</button></section></div>}
    {importPdf&&<ImportPdfModal file={importPdf} project={project} remaining={Math.max(0,10-scoped.filter(j=>j.origin==="uploaded"&&j.pdf_import_id).length)} onClose={()=>setImportPdf(null)} onImported={async(id,imported)=>{merge(imported);await openProject(id);const list=await api<{projects:Project[]}>("/projects");setProjects(list.projects);}}/>}
    {exportPdf&&project&&<ExportPdfModal key={project.id} project={project} jobs={scoped} onClose={()=>setExportPdf(false)}/>}
    {history&&<div className="overlay" onClick={()=>setHistory(false)}><section className="drawer stories-drawer" role="dialog" aria-modal="true" aria-label="My stories" onClick={e=>e.stopPropagation()}><div className="drawer-head"><div><span className="eyebrow">YOUR LIBRARY</span><h2>My stories</h2></div><button className="close" aria-label="Close stories" onClick={()=>setHistory(false)}>&#215;</button></div><p className="muted">Pick up where your imagination left off.</p><div className="library-actions"><button className="primary" onClick={newStory}>+ New story</button><button className="outline" disabled={storiesLoading} onClick={()=>void refreshStories()}>Refresh</button></div>
    {storiesLoading&&<p role="status" className="muted">{storiesLoaded?"Refreshing stories...":"Loading stories..."}</p>}
    {storiesError&&<div className="inline-error" role="alert"><p>{storiesError}</p><button className="outline" onClick={()=>void refreshStories()}>Retry</button></div>}
    {projects.length===0&&storiesLoaded&&!storiesLoading&&!storiesError&&<div className="library-empty"><h3>Your next story starts here</h3><p>Stories you make will live here.</p><p>Stories are saved to this browser's anonymous session. Use the same site and browser profile to find earlier work. Reconnecting a Mage key does not restore another session.</p></div>}
    <div className="story-list">{projects.map(p=>{const thumbnail=jobs.filter(j=>j.project_id===p.id&&j.type==="manga"&&j.status==="completed"&&!j.expired&&j.output_url).at(-1)?.output_url||p.thumbnail_url;return <button className="story-row" key={p.id} aria-current={project?.id===p.id?"true":undefined} disabled={!!openingStory} onClick={()=>{setOpeningStory(p.id);setStoriesError("");void openProject(p.id).catch(e=>setStoriesError(errorText(e))).finally(()=>setOpeningStory(null));}}><span className="story-thumbnail"><span aria-hidden="true">&#28459;</span>{thumbnail&&<img src={thumbnail} alt="" loading="lazy" onError={e=>{e.currentTarget.hidden=true;}}/>}</span><span className="story-details"><strong>{p.title}</strong><span>{openingStory===p.id?"Opening...":jobs.some(j=>j.project_id===p.id&&active(j))?"In progress":new Date(p.created_at).toLocaleDateString()}</span>{project?.id===p.id&&<small>Current story</small>}</span><span aria-hidden="true">&#8594;</span></button>;})}</div><p className="session-note">Saved to this browser's anonymous session.</p></section></div>}
    {zoom&&<div className="lightbox" role="dialog" aria-modal="true" aria-label="Manga preview" onClick={()=>setZoom(null)}><button className="close" aria-label="Close manga preview" onClick={()=>setZoom(null)}>×</button><img src={zoom} alt="Enlarged manga"/></div>}
  </div>;
}
