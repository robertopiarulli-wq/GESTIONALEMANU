// Pure state transitions shared by browser and tests. No network or credentials.
export function snapshot(rows, evidence={}) {
 const records=Object.create(null);
 for(const r of rows){if(typeof r.id!=='string'||!r.id||Object.hasOwn(records,r.id))throw Error('ID non valido o duplicato'); records[r.id]=structuredClone(r);}
 return {version:1,records,evidence:structuredClone(evidence),outbox:[]};
}
const editable=new Set(['stato_visita','note_visita','note_interne','ultima_chiamata','prossimo_appuntamento','alert','nome','categoria','comune','indirizzo','telefono','email','sito_web','priorita_commerciale']);
const states=new Set(['nuovo','da_visitare','visitato','non_interessa','cliente','cestino','da_ricontattare','in_trattativa']);
export function edit(s,id,patch,opId){
 if(!Object.hasOwn(s.records,id)||!opId||s.outbox.some(o=>o.opId===opId))throw Error('Operazione non valida');
 const before={}, after={};
 for(const [k,v] of Object.entries(patch)){if(!editable.has(k)||(v!==null&&typeof v!=='string')||(k==='stato_visita'&&!states.has(v)))throw Error('Campo non valido'); if(s.records[id][k]!==v){before[k]=s.records[id][k]??null;after[k]=v;}}
 if(!Object.keys(after).length)return s;
 const changed=Object.hasOwn(after,'stato_visita');
 const stamp=new Date().toISOString();
 const transition=changed?{id:'state:'+opId,recordId:id,date:stamp,type:'Cambio stato',status:'transition',from:before.stato_visita,to:after.stato_visita}:null;
 return {...s,records:{...s.records,[id]:{...s.records[id],...after}},activities:transition?[...(s.activities||[]),transition]:s.activities||[],outbox:[...s.outbox,{opId,id,before,after,...(changed?{stamp}:{})}]};
}
export function search(s,{comune='',categoria='',stato='',q='',fonte=''}={}){const norm=v=>String(v??'').normalize('NFD').replace(/\p{M}/gu,'').toLowerCase();return Object.values(s.records).filter(r=>(!comune||r.comune===comune)&&(!categoria||r.categoria===categoria)&&(!stato||r.stato_visita===stato)&&(!fonte||(fonte==='__multi' ? sourceNames(s,r.id).length>=2 : fonte==='__none' ? !sourceNames(s,r.id).length : sourceNames(s,r.id).includes(fonte)))&&(!q||norm([r.nome,r.indirizzo,r.telefono,...sourceNames(s,r.id)].join(' ')).includes(norm(q))));}
export function moveMany(s,ids,status,makeId){return [...new Set(ids)].reduce((a,id)=>edit(a,id,{stato_visita:status},makeId()),s);}
// Refresh only with no pending local operations; never replace offline edits.
export function refreshArchive(s,rows,evidence){if(s.outbox.length)throw Error('Modifiche locali pendenti: aggiornamento bloccato');return {...s,...snapshot(rows,evidence),activities:s.activities||[]};}

export function sourceNames(s,id){return [...new Set(s.evidence?.[id]||[])];}
export function sourceCounts(s,rows){const counts=new Map();for(const r of rows)for(const f of sourceNames(s,r.id))counts.set(f,(counts.get(f)||0)+1);return counts;}

export function applyDelta(s,d){
 if(s.outbox.length)throw Error('Modifiche pendenti');
 const records=Object.assign(Object.create(null),s.records),evidence=Object.assign(Object.create(null),s.evidence),events=new Map((s.activities||[]).map(e=>[e.id,e]));
 for(const id of d.delete){delete records[id];delete evidence[id];}
 for(const x of d.upsert){records[x.row.id]=x.row;evidence[x.row.id]=x.evidence;}
 for(const id of d.deleteEvents)events.delete(id);
 for(const e of d.events)events.set(e.id,e);
 return {...s,records,evidence,activities:[...events.values()]};
}
