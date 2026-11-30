export const day=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
export function period(date,mode){const d=new Date(date+'T12:00:00');if(!Number.isFinite(+d))throw Error('Data non valida');const a=new Date(d),b=new Date(d);if(mode==='week'){a.setDate(d.getDate()-(d.getDay()+6)%7);b.setTime(+a);b.setDate(a.getDate()+6);}else if(mode==='month'){a.setDate(1);b.setMonth(b.getMonth()+1,0);}return [day(a),day(b)];}
export function events(s){return [...(s.activities||[]),...Object.values(s.records).filter(r=>r.prossimo_appuntamento&&!['cestino','non_interessa'].includes(r.stato_visita)).map(r=>({id:'next:'+r.id,recordId:r.id,date:String(r.prossimo_appuntamento).replace(' ','T'),type:'Appuntamento',status:'planned',notes:r.alert||''}))];}
export function recordActivity(s,id,event,opId){if(!Object.hasOwn(s.records,id)||!opId||s.outbox.some(o=>o.opId===opId)||!['Chiamata','Visita','Appuntamento','Email','Ricontatto','Altro'].includes(event.type)||!['done','planned'].includes(event.status)||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(event.date)||!Number.isFinite(Date.parse(event.date)))throw Error('Attività non valida');const a={id:opId,recordId:id,date:event.date,type:event.type,status:event.status,notes:String(event.notes||'')};return {...s,activities:[...(s.activities||[]),a],outbox:[...s.outbox,{opId,id,kind:'activity',event:a}]};}
export function report(s,rows,date,mode){const [start,end]=period(date,mode),ids=new Set(rows.map(r=>r.id));const all=events(s).filter(e=>ids.has(e.recordId)&&e.date.slice(0,10)>=start&&e.date.slice(0,10)<=end).sort((a,b)=>a.date.localeCompare(b.date));return {start,end,done:all.filter(e=>e.status==='done'),planned:all.filter(e=>e.status==='planned')};}
// Preserve previous event versions in the durable outbox; legacy appointments
// are converted atomically to explicit events when first edited.
export function changeActivity(s,eventId,patch,opId){
 const old=events(s).find(e=>e.id===eventId);if(!old||!opId||s.outbox.some(o=>o.opId===opId))throw Error('Operazione non valida');
 if(old.status!=='planned')throw Error('Attività già chiusa');
 const next={...old,...Object.fromEntries(Object.entries(patch).filter(([k])=>['date','type','status','notes'].includes(k)))};
 if(!['done','planned','cancelled'].includes(next.status)||!['Chiamata','Visita','Appuntamento','Email','Ricontatto','Altro'].includes(next.type)||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(next.date)||!Number.isFinite(Date.parse(next.date)))throw Error('Attività non valida');
 const legacy=eventId.startsWith('next:');if(legacy)next.id=opId;
 const records=legacy?{...s.records,[old.recordId]:{...s.records[old.recordId],prossimo_appuntamento:''}}:s.records;
 return {...s,records,activities:[...(s.activities||[]).filter(e=>e.id!==eventId),next],outbox:[...s.outbox,{opId,id:old.recordId,kind:'activity_change',before:old,event:next,legacy}]};
}
