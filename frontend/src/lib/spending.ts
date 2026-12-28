import type {Model,ModelParams} from "./studio";
export function spendingEstimate(model:Model|undefined,params:ModelParams,video:boolean,editing=false):string {
    if(!model||editing)return "Estimate unavailable";
    const resolution=String(params.resolution||model.defaults.resolution).toLowerCase();
    const audio=model.supports_audio_toggle?(params.generate_audio??params.audio??model.audio_default):null;
    const seconds=video?Number(params.duration||model.defaults.duration):0;
    const rows=model.estimates?.filter(r=>r.resolution.toLowerCase()===resolution&&r.audio===audio);
    const row=rows?.find(r=>r.seconds===seconds)||rows?.[0];
    if(!row||(video&&(!Number.isFinite(seconds)||seconds<=0||!row.seconds)))return "Estimate unavailable";
    const gems=Math.round(row.gems*(video?seconds/row.seconds:1));
    return "Est. ~"+gems.toLocaleString("en-US")+" Gems";
}
export function spendingSummary(model:string,params:ModelParams):string {
    return [model,params.duration?params.duration+" seconds":null,params.resolution,params.aspect_ratio,
        (params.generate_audio??params.audio)===undefined?null:(params.generate_audio??params.audio)?"Audio on":"Audio off"].filter(Boolean).join(" / ");
}
export function confirmSpend(action:string,model:string,params:ModelParams,estimate:string,visitor:boolean):boolean {
    return window.confirm([action,spendingSummary(model,params),estimate,
        visitor?"Uses Gems from your connected Mage account.":"Uses Gems from the server account.",
        "Estimate only; actual Mage charges may differ. Continue?"].join("\n"));
}
