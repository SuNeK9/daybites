"use client";
import { useEffect, useRef, useState } from "react";
import { versionHeader, type Capabilities } from "@/client/task-api";
import { mergeTurns, type Turn } from "@/lib/chat-window";
import type { DayChange } from "@/lib/day-chat";
import type { LetterData } from "./Letter";

type DayResponse = {
  turns:Turn[];
  letter?:LetterData;
  resume?:{change:DayChange; reply:string; turnId:string};
  runtime?:Capabilities;
};

export function useConversation({hosted,active,day,load}:{
  hosted:boolean; active:boolean; day:string;
  load:(response:DayResponse)=>Promise<void>;
}){
  const [loaded,setLoaded]=useState("");
  const [history,setTurns]=useState<Turn[]>([]);
  const refs=useRef({load});
  const [failed,setFailed]=useState("");
  const [attempt,setAttempt]=useState(0);
  const scope=useRef<string|undefined>(undefined);
  useEffect(()=>{refs.current={load}});
  useEffect(()=>{
    if(!hosted||!active)return;
    let stale=false,token=0;
    const cancel=new AbortController();
    async function read(){
      const seq=++token;
      try{
        const r=await fetch("/api/chat-day?day="+day,{cache:"no-store",headers:versionHeader,signal:cancel.signal});
        if(!r.ok)throw Error();
        const data:DayResponse=await r.json();
        if(stale||token!==seq)return;
        const incoming=data.runtime?.scope;
        if(scope.current && incoming && scope.current!==incoming){
          setLoaded("");setTurns([]);window.location.reload();return;
        }
        if(incoming)scope.current=incoming;
        setTurns(prev=>mergeTurns(data.turns,prev,day));
        await refs.current.load(data);
        if(!stale&&token===seq){setLoaded(day);setFailed("")}
      }catch{
        if(!stale&&token===seq)setFailed(day);
      }
    }
    function resume(){
      if(!document.hidden)void read();
    }
    void read();
    document.addEventListener("visibilitychange",resume);
    window.addEventListener("online",resume);
    return ()=>{
      stale=true;cancel.abort();
      document.removeEventListener("visibilitychange",resume);
      window.removeEventListener("online",resume);
    };
  },[active,hosted,day,attempt]);
  function retry(){setFailed("");setLoaded("");setAttempt(n=>n+1)}
  return {history,setTurns,loaded:!hosted||(loaded===day&&failed!==day),retry,
    connectionError:hosted&&failed===day};
}
